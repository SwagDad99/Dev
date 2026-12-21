"""Place both halves on one larger board, so a single piece of stock makes the whole mold.

Usage:  python stack_halves.py OUTDIR STOCK_X STOCK_Y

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
    outdir, sx, sy = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    lay = json.load(open(os.path.join(outdir, 'layout.json')))
    bx, by = lay['board_x'], lay['board_y']
    if bx > sx + 1e-6 or 2 * by > sy + 1e-6:
        sys.exit(f'each half needs {bx:g} x {by:g} mm; two of them do not fit on {sx:g} x {sy:g} mm stock')
    ox = (sx - bx) / 2                      # centre the halves across the stock
    ya = sy - by                            # half A sits in the back area
    jobs = {
        'A': (lambda x, y: (x + ox, y + ya), lambda i, j: (i, j),
              f'Half A area: X{ox:g}-{ox + bx:g} Y{ya:g}-{sy:g}, pour edge = back of stock'),
        # 180 degree turn keeps arc direction (G2 stays G2); only the arc offsets flip sign
        'B': (lambda x, y: (ox + bx - x, by - y), lambda i, j: (-i, -j),
              f'Half B area: X{ox:g}-{ox + bx:g} Y0-{by:g}, turned 180 deg, pour edge = front of stock'),
    }
    fig, ax = plt.subplots(figsize=(7, 7 * sy / sx))
    colors = {1: '#e8710a', 2: '#1a73e8'}
    for H, (fxy, fij, note) in jobs.items():
        src = os.path.join(outdir, f'Mold_Half_{H}_complete.nc')
        dst = os.path.join(outdir, f'Stock_Half_{H}.nc')
        lines = transform(open(src).readlines(), fxy, fij, note)
        lines.insert(0, f'(Stock {sx:g} x {sy:g} mm. {note})')
        open(dst, 'w').write('\n'.join(lines) + '\n')
        for tool, sg in sorted(toolpaths(dst).items(), reverse=True):
            ax.add_collection(LineCollection(sg, colors=colors.get(tool, 'k'), linewidths=0.3 if tool == 1 else 0.15))
        print('wrote', dst)
    ax.plot([0, sx, sx, 0, 0], [0, 0, sy, sy, 0], 'k-', lw=1)
    ax.plot([0, sx], [sy - by] * 2, 'r--', lw=1)
    if sy - by != by:
        ax.plot([0, sx], [by] * 2, 'r--', lw=1)
    ax.annotate('half A - pour edge (back)', (sx / 2, sy + 1), ha='center', va='bottom', fontsize=8)
    ax.annotate('half B - pour edge (front)', (sx / 2, -1), ha='center', va='top', fontsize=8)
    ax.annotate('cut apart here', (2, sy - by + 1), color='r', fontsize=8)
    ax.set_xlim(-5, sx + 5); ax.set_ylim(-6, sy + 6); ax.set_aspect('equal')
    ax.set_title(f'{sx:g} x {sy:g} mm stock: T1 orange, T2 blue')
    png = os.path.join(outdir, 'stock_layout.png')
    plt.savefig(png, dpi=90, bbox_inches='tight')
    cut = f'Y = {by:g}' if sy - by == by else f'Y = {by:g} and Y = {sy - by:g}'
    print(f'wrote {png}\ncut the stock apart along {cut} (keep the kerf on the waste side if there is room)')


if __name__ == '__main__':
    main()
