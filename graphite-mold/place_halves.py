"""Place mold halves anywhere on a piece of stock, turned in 90 degree steps.

Usage:  python place_halves.py OUTDIR STOCK_X STOCK_Y SLOT [SLOT ...]
        SLOT = NAME:HALF:X:Y:ROT   e.g.  Set1_A:A:0:0:90

For each slot, takes OUTDIR/Mold_Half_<HALF>_complete.nc, turns it ROT degrees counter-clockwise
(0, 90, 180 or 270), moves it so the half's area starts at X, Y on the stock, and writes
OUTDIR/<NAME>.nc. All files share one work zero: X0 Y0 = front-left corner of the stock, Z0 = top.
ROT 90 puts a half's pour edge on its left, 270 on its right, 180 at the front.
Also writes OUTDIR/stock_layout.png. Fails if a half runs off the stock or two halves overlap.

Example, two full sets of 66 x 55 mm halves on a 4.5 x 5.5 in block, from the front-left corner,
pour edges facing out to the left and right:
  python place_halves.py out 114.3 139.7 Set1_A:A:0:0:90 Set1_B:B:58:0:270 Set2_A:A:0:69:90 Set2_B:B:58:69:270
"""
import json
import os
import re
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection

from preview import toolpaths

NUM = re.compile(r'([XYIJ])(-?[\d.]+)')


def rotation(rot, bx, by, X, Y):
    """(xy transform, ij transform, footprint w, h) for a half turned rot degrees CCW, placed at X, Y."""
    if rot == 0:
        return (lambda x, y: (X + x, Y + y)), (lambda i, j: (i, j)), bx, by
    if rot == 90:
        return (lambda x, y: (X + by - y, Y + x)), (lambda i, j: (-j, i)), by, bx
    if rot == 180:
        return (lambda x, y: (X + bx - x, Y + by - y)), (lambda i, j: (-i, -j)), bx, by
    if rot == 270:
        return (lambda x, y: (X + y, Y + bx - x)), (lambda i, j: (j, -i)), by, bx
    raise SystemExit(f'ROT must be 0, 90, 180 or 270, not {rot}')


def transform(lines, fxy, fij, note):
    out = []
    for raw in lines:
        line = raw.rstrip('\n')
        if re.match(r'\((CLAMPS:|  RACK \d+: X|    (PASSES|comes within) )', line):
            continue                            # clamp areas are in the half's own coordinates: wrong once moved
        if line.startswith('(WCS:'):
            out.append(f'(WCS: X0 Y0 = front-left corner of the STOCK, Z0 = top of stock. {note})')
            continue
        if line.strip() == 'G0 X0 Y0' or line.startswith('(') or not re.match(r'^G[0-3]\b', line):
            out.append(line)                    # comments, M-codes, Z-only moves, the park move
            continue
        w = dict((k, float(v)) for k, v in NUM.findall(line))
        if ('X' in w) != ('Y' in w):
            raise ValueError(f'move with only one of X/Y cannot be turned safely: {line}')
        if 'X' in w:
            w['X'], w['Y'] = fxy(w['X'], w['Y'])
        if 'I' in w or 'J' in w:               # turning keeps arc direction; only the offsets turn
            w['I'], w['J'] = fij(w.get('I', 0.0), w.get('J', 0.0))
        out.append(NUM.sub(lambda m: f'{m.group(1)}{round(w[m.group(1)], 3) + 0.0:.3f}', line))
    return out


def main():
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    outdir, sx, sy = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    lay = json.load(open(os.path.join(outdir, 'layout.json')))
    bx, by = lay['board_x'], lay['board_y']
    slots = []
    for spec in sys.argv[4:]:
        name, half, x, y, rot = spec.split(':')
        fxy, fij, w, h = rotation(int(rot), bx, by, float(x), float(y))
        slots.append((name, half.upper(), float(x), float(y), int(rot), fxy, fij, w, h))
    for i, (n1, _, x1, y1, _, _, _, w1, h1) in enumerate(slots):
        if x1 < -1e-6 or y1 < -1e-6 or x1 + w1 > sx + 1e-6 or y1 + h1 > sy + 1e-6:
            sys.exit(f'{n1} ({w1:g} x {h1:g} mm at X{x1:g} Y{y1:g}) runs off the {sx:g} x {sy:g} stock')
        for n2, _, x2, y2, _, _, _, w2, h2 in slots[i + 1:]:
            if x1 < x2 + w2 - 1e-6 and x2 < x1 + w1 - 1e-6 and y1 < y2 + h2 - 1e-6 and y2 < y1 + h1 - 1e-6:
                sys.exit(f'{n1} and {n2} overlap')
    fig, ax = plt.subplots(figsize=(7, 7 * sy / sx))
    colors = {101: '#e8710a', 206: '#1a73e8'}
    for name, half, x, y, rot, fxy, fij, w, h in slots:
        note = f'{name}: half {half} in X{x:g}-{x + w:g} Y{y:g}-{y + h:g}, turned {rot} deg'
        lines = transform(open(os.path.join(outdir, f'Mold_Half_{half}_complete.nc')).readlines(), fxy, fij, note)
        lines.insert(0, f'(Stock {sx:g} x {sy:g} mm. {note})')
        dst = os.path.join(outdir, f'{name}.nc')
        open(dst, 'w').write('\n'.join(lines) + '\n')
        for tool, sg in sorted(toolpaths(dst).items(), reverse=True):
            ax.add_collection(LineCollection(sg, colors=colors.get(tool, 'k'), linewidths=0.3 if tool == 101 else 0.15))
        ax.plot([x, x + w, x + w, x, x], [y, y, y + h, y + h, y], 'r--', lw=0.8)
        ax.annotate(name, (x + 1, y + h - 4), color='r', fontsize=8)
        print(f'wrote {dst}  ({note})')
    ax.plot([0, sx, sx, 0, 0], [0, 0, sy, sy, 0], 'k-', lw=1)
    ax.set_xlim(-5, sx + 5); ax.set_ylim(-5, sy + 5); ax.set_aspect('equal')
    ax.set_title(f'{sx:g} x {sy:g} mm stock (front edge at the bottom): T1 orange, T2 blue')
    png = os.path.join(outdir, 'stock_layout.png')
    plt.savefig(png, dpi=90, bbox_inches='tight')
    print('wrote', png)


if __name__ == '__main__':
    main()
