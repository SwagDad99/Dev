"""Check Carvera NC files from cam.py before they go to the machine.

Usage:  python check_nc.py FILE.nc [FILE.nc ...]     (exit code 1 if any check fails)

Each file must have:
  * M6 tool calls in order: T1 then T2 for a mold half, plus T3 when it has a logo for the V-bit
    (a pin_test.py file has only T1); a --conservative job has up to six tools, T1 to T6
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
    elif tools != [str(k) for k in range(1, len(m6) + 1)]:
        errors.append(f'expected M6 T1, T2, ... in order, found {tools}')
    if len(m30) != 1:
        errors.append(f'expected 1 M30, found {len(m30)}')
    elif m30[0][0] != lines[-1][0]:
        errors.append(f'M30 on line {m30[0][0]} is not the last command (line {lines[-1][0]})')
    # spindle state and tool state walk-through
    tool, spindle = None, False
    for n, l in lines:
        if re.match(r'^M0?6\b', l):
            if spindle:
                errors.append(f'line {n}: tool change with the spindle running (no M5)')
            tool, spindle = l, False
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
