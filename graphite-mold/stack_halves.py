"""Place both halves on one larger board, so a single piece of stock makes the whole mold.

Usage:  python stack_halves.py OUTDIR STOCK_X STOCK_Y [--layout ends|corner] [--gap 3]

  --layout ends    (default) half A in the back area with its pour edge on the stock's back edge,
                   half B in the front area turned 180 degrees, pour edge on the front edge
  --layout corner  pack both halves into the front-left corner to leave the rest of the stock free:
                   half A at X0 Y0, half B behind it (turned 180 degrees, pour edges facing each
                   other) with --gap mm of wood between them. Nothing is cut out of the stock.

Takes OUTDIR/Mold_Half_A_complete.nc and Mold_Half_B_complete.nc (each made for a board_x x board_y
area, see build_mold.py --board-x/--board-y) and writes, in OUTDIR:
  Stock_Half_A.nc   half A in the back area, pour edge on the stock's back edge (Y = STOCK_Y)
  Stock_Half_B.nc   half B in the front area, turned 180 degrees, pour edge on the stock's front edge (Y = 0)
  stock_layout.png  both toolpaths on the stock outline

Both files use the same work zero: X0 Y0 = front-left corner of the stock, Z0 = top face.
Run A, then B (or the other way round) without moving the stock, then cut the stock in two along the
line printed below. Each piece is one mold half; the pins line them up.
"""
import json
import os
import re
import argparse
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection

from preview import toolpaths

NUM = re.compile(r'([XYIJ])(-?[\d.]+)')


def transform(lines, fn_xy, fn_ij, note):
    out = []
    for raw in lines:
        line = raw.rstrip('\n')
        if re.match(r'\((CLAMPS:|  RACK \d+: X|    (PASSES|comes within) )', line):
            continue                            # clamp areas are in the half's own coordinates: wrong once moved
        if line.startswith('(WCS:'):
            out.append(f'(WCS: X0 Y0 = front-left corner of the STOCK, Z0 = top of stock. {note})')
            continue
        if line.strip() == 'G0 X0 Y0':          # park move: keep it at the stock corner
            out.append(line)
            continue
        if line.startswith('(') or not re.match(r'^G[0-3]\b', line):
            out.append(line)
            continue
        w = dict((k, float(v)) for k, v in NUM.findall(line))
        if 'X' in w or 'Y' in w:
            if not ('X' in w and 'Y' in w):
                raise ValueError(f'move with only one of X/Y cannot be transformed safely: {line}')
            w['X'], w['Y'] = fn_xy(w['X'], w['Y'])
        if 'I' in w or 'J' in w:
            w['I'], w['J'] = fn_ij(w.get('I', 0.0), w.get('J', 0.0))
        def put(m):
            return f'{m.group(1)}{round(w[m.group(1)], 3) + 0.0:.3f}'   # never -0.000
        out.append(NUM.sub(put, line))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('outdir')
    ap.add_argument('stock_x', type=float)
    ap.add_argument('stock_y', type=float)
    ap.add_argument('--layout', choices=['ends', 'corner'], default='ends')
    ap.add_argument('--gap', type=float, default=3.0, help='wood between the halves for --layout corner, mm')
    args = ap.parse_args()
    outdir, sx, sy = args.outdir, args.stock_x, args.stock_y
    lay = json.load(open(os.path.join(outdir, 'layout.json')))
    bx, by = lay['board_x'], lay['board_y']
    gap = args.gap if args.layout == 'corner' else sy - 2 * by
    if bx > sx + 1e-6 or 2 * by + max(gap, 0) > sy + 1e-6:
        sys.exit(f'each half needs {bx:g} x {by:g} mm; two of them do not fit on {sx:g} x {sy:g} mm stock')
    ox = 0.0 if args.layout == 'corner' else (sx - bx) / 2
    ya = sy - by if args.layout == 'ends' else 0.0      # front edge of half A's area
    yb0 = 0.0 if args.layout == 'ends' else by + gap    # front edge of half B's area
    a_note = (f'Half A area: X{ox:g}-{ox + bx:g} Y{ya:g}-{ya + by:g}, pour edge '
              + ('= back of stock' if args.layout == 'ends' else f'at Y{ya + by:g} facing half B'))
    b_note = (f'Half B area: X{ox:g}-{ox + bx:g} Y{yb0:g}-{yb0 + by:g}, turned 180 deg, pour edge '
              + ('= front of stock' if args.layout == 'ends' else f'at Y{yb0:g} facing half A'))
    jobs = {
        'A': (lambda x, y: (x + ox, y + ya), lambda i, j: (i, j), a_note),
        # 180 degree turn keeps arc direction (G2 stays G2); only the arc offsets flip sign
        'B': (lambda x, y: (ox + bx - x, yb0 + by - y), lambda i, j: (-i, -j), b_note),
    }
    fig, ax = plt.subplots(figsize=(7, 7 * sy / sx))
    colors = {101: '#e8710a', 206: '#1a73e8'}
    for H, (fxy, fij, note) in jobs.items():
        src = os.path.join(outdir, f'Mold_Half_{H}_complete.nc')
        dst = os.path.join(outdir, f'Stock_Half_{H}.nc')
        lines = transform(open(src).readlines(), fxy, fij, note)
        lines.insert(0, f'(Stock {sx:g} x {sy:g} mm. {note})')
        open(dst, 'w').write('\n'.join(lines) + '\n')
        for tool, sg in sorted(toolpaths(dst).items(), reverse=True):
            ax.add_collection(LineCollection(sg, colors=colors.get(tool, 'k'), linewidths=0.3 if tool == 101 else 0.15))
        print('wrote', dst)
    ax.plot([0, sx, sx, 0, 0], [0, 0, sy, sy, 0], 'k-', lw=1)
    for x0, y0 in ((ox, ya), (ox, yb0)):
        ax.plot([x0, x0 + bx, x0 + bx, x0, x0], [y0, y0, y0 + by, y0 + by, y0], 'r--', lw=0.8)
    ax.annotate('half A', (ox + 1, ya + 1), color='r', fontsize=8)
    ax.annotate('half B', (ox + 1, yb0 + by - 4), color='r', fontsize=8)
    ax.set_xlim(-5, sx + 5); ax.set_ylim(-6, sy + 6); ax.set_aspect('equal')
    ax.set_title(f'{sx:g} x {sy:g} mm stock: T1 orange, T2 blue')
    png = os.path.join(outdir, 'stock_layout.png')
    plt.savefig(png, dpi=90, bbox_inches='tight')
    used_y = max(ya, yb0) + by
    print(f'wrote {png}\nhalves use X {ox:g}-{ox + bx:g}, Y 0-{used_y:g} of the {sx:g} x {sy:g} stock')

if __name__ == '__main__':
    main()
