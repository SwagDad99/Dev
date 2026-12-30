"""Cut ONE alignment pin hole, to test the pin fit in a new material before cutting a whole mold half.

Usage:  python pin_test.py OUT.nc [--layout layout.json] [--half A] [--pin 0] [--material graphite]
                          [--pin-d 4.1] [--depth 10] [--x X --y Y]

By default the hole goes where pin number PIN of HALF sits in layout.json (from build_mold.py), in the
half's own coordinates: X0 Y0 = front-left corner of the mold block, Z0 = its top face. So if the fit is
good, the hole is a real one and the full job can be run on the same block afterwards (its helix just
re-cuts the same hole). --x / --y put it anywhere instead, e.g. on a scrap. --pin-d and --depth default
to the layout's values. The tool and its speeds are T1 of the material profile in cam.py, the same bit
that cuts the pin holes in the full job, with the same helical entry at the ramp angle.
"""
import argparse
import json
import numpy as np

import cam


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    ap.add_argument('--layout')
    ap.add_argument('--half', default='A', choices=['A', 'B'])
    ap.add_argument('--pin', type=int, default=0, help='which pin of the half (0-3)')
    ap.add_argument('--material', choices=sorted(cam.PROFILES), default='graphite')
    ap.add_argument('--pin-d', type=float)
    ap.add_argument('--depth', type=float)
    ap.add_argument('--x', type=float)
    ap.add_argument('--y', type=float)
    a = ap.parse_args()

    lay = json.load(open(a.layout)) if a.layout else {}
    d = a.pin_d or lay.get('pin_d') or 4.1
    depth = a.depth or lay.get('pin_depth') or 10.0
    if a.x is not None and a.y is not None:
        x, y, where = a.x, a.y, f'X{a.x:g} Y{a.y:g}'
    elif lay:
        x, y = lay['halves'][a.half]['pins'][a.pin]
        where = f'pin {a.pin + 1} of half {a.half}, X{x:.2f} Y{y:.2f}'
    else:
        ap.error('give --layout or --x and --y')
    t = dict(cam.PROFILES[a.material]['T1'])
    if d <= 2 * t['R']:
        ap.error(f'hole {d} mm is not bigger than the {2 * t["R"]:.3f} mm tool')

    prog = cam.Program([
        f'(PIN FIT TEST - one alignment pin hole, {d:g} mm x {depth:g} mm deep. Material: {a.material.upper()})',
        '(TOOLS - RACK = library rack number:)',
        f'(  T1 = RACK {t["n"]} = {t["name"]} : helical pin hole)',
        f'(Hole at {where}. Helix at {cam.RAMP_DEG:g} deg. Auto Leveling off, probe Z0 on the top face.)',
        '(WCS: X0 Y0 = front-left corner of the mold block, Z0 = top of the block)',
    ])
    prog.tool(t, f'PIN HOLE {d:g} x {depth:g} mm')
    prog.helix_hole(x, y, d, depth, t['R'], t['plunge'])
    prog.finish(a.out, (lay["board_x"], lay["board_y"]) if lay else None)
    print(f'{a.out}: hole {d:g} x {depth:g} mm at {where}, rack {t["n"]}, {prog.minutes:.1f} min')


if __name__ == '__main__':
    main()
