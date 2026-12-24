"""Check Carvera NC files from cam.py before they go to the machine.

Usage:  python check_nc.py FILE.nc [FILE.nc ...]     (exit code 1 if any check fails)

Each file must have:
  * one to six M6 calls numbered T1, T2, T3 ... in order (the light strip shows segments for T1 to T6 only), each with
    its 3-digit rack number in the comment: M6 T2 (RACK 407 = ...)
  * M493.2 T-1 right before every M6, so a number left loaded by an earlier job cannot skip the change and measuring
  * vacuum on (M851) before any cutting move, and off (M852) at every tool change and at the end
  * a spindle start (M3 S...) after each M6, before any cutting move
  * the spindle stopped (M5) before every tool change after the first
  * exactly one M30, and it is the last command in the file
  * no cutting move (G1/G2/G3) before the first tool call
  * every M600 pause (paper test after a tool change) comes with the spindle off
  * no nested or unclosed parentheses in comments (the controller cannot parse them)
"""
import re
import sys


def code_lines(path):
    for n, raw in enumerate(open(path), 1):
        line = re.sub(r'\(.*?\)|;.*$', '', raw).strip().upper()
        if line:
            yield n, line


def check(path):
    errors = []
    for n, raw in enumerate(open(path), 1):
        depth = 0
        for ch in raw:
            depth += (ch == '(') - (ch == ')')
            if depth > 1 or depth < 0:
                break
        if depth != 0:
            errors.append(f'line {n}: nested or unbalanced parentheses in a comment')
            break
    lines = list(code_lines(path))
    m6 = [(n, l) for n, l in lines if re.match(r'^M0?6\b', l)]
    m30 = [(n, l) for n, l in lines if re.search(r'\bM30\b', l)]
    tools = [re.search(r'T(\d+)', l).group(1) if re.search(r'T(\d+)', l) else '?' for _, l in m6]
    if not 1 <= len(m6) <= 6:
        errors.append(f'expected 1 to 6 M6 calls, found {len(m6)}')
    elif tools != [str(i) for i in range(1, len(m6) + 1)]:
        errors.append(f'expected M6 T1, T2, T3 ... in order, found {tools}')
    raw_m6 = [raw.strip() for raw in open(path) if raw.upper().startswith('M6 ')]
    racks = [re.fullmatch(r'M6 T\d \(RACK ([1-9]\d\d) = [^()]+\)', raw) for raw in raw_m6]
    if len(raw_m6) != len(m6) or not all(racks):
        errors.append('every M6 line needs its rack number: M6 T2 (RACK 407 = name)')
    elif any(a[1] == b[1] for a, b in zip(racks, racks[1:])):
        errors.append('the same rack number is called twice in a row')
    if any(re.match(r'^M0?6\b', l) and (i == 0 or lines[i - 1][1] != 'M493.2 T-1') for i, (_, l) in enumerate(lines)):
        errors.append('M6 without M493.2 T-1 right before it: the machine may skip the tool change')
    if len(m30) != 1:
        errors.append(f'expected 1 M30, found {len(m30)}')
    elif m30[0][0] != lines[-1][0]:
        errors.append(f'M30 on line {m30[0][0]} is not the last command (line {lines[-1][0]})')
    # spindle state and tool state walk-through
    tool, spindle, vacuum = None, False, False
    for n, l in lines:
        if re.match(r'^M0?6\b', l):
            if spindle:
                errors.append(f'line {n}: tool change with the spindle running (no M5)')
            if vacuum:
                errors.append(f'line {n}: tool change with the vacuum on (no M852)')
            tool, spindle = l, False
        elif re.match(r'^M851\b', l):
            vacuum = True
        elif re.match(r'^M852\b', l):
            vacuum = False
        elif re.match(r'^M600\b', l):
            if spindle:
                errors.append(f'line {n}: M600 pause with the spindle running')
        elif re.match(r'^M0?3\b', l):
            spindle = True
        elif re.match(r'^M0?5\b', l):
            spindle = False
        elif re.match(r'^G0?[123]\b', l):
            if tool is None:
                errors.append(f'line {n}: cutting move before the first tool call')
                break
            if not spindle:
                errors.append(f'line {n}: cutting move with the spindle off')
                break
            if not vacuum:
                errors.append(f'line {n}: cutting move with the vacuum off')
                break
    if vacuum:
        errors.append('the vacuum is still on at the end (no M852)')
    return len(m6), len(m30), errors


def main():
    ok = True
    for path in sys.argv[1:]:
        n6, n30, errors = check(path)
        status = 'OK ' if not errors else 'FAIL'
        print(f'{status} {path}: {n6} x M6, {n30} x M30' + ''.join(f'\n     - {e}' for e in errors))
        ok &= not errors
    sys.exit(0 if ok and len(sys.argv) > 1 else 1)


if __name__ == '__main__':
    main()
