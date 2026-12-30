"""Engrave one letter on the flat face of a mold block, to tell the halves apart.

Usage:  python label.py OUT.nc A|B --x 38 --y 30.5 [--height 8] [--depth 0.3] [--board 50 50]

X/Y is the middle of the letter in the block's own zero (front-left corner, Z0 = top face), read from the front.
Pick a spot clear of the cavity, pins and vents of BOTH halves: the faces touch when the mold is closed.
Bit: #304 (0.1 mm 60 deg V-bit), same feeds and bite as in cam.py's conservative files. Run check_nc.py on the result.
"""
import argparse
import numpy as np
import cam


def bowl(x0, y0, y1, w):
    """Right-hand bowl of a B: out from the stem, round, and back to it."""
    r = (y1 - y0) / 2
    a = np.linspace(np.pi / 2, -np.pi / 2, 25)
    return [(x0, y1)] + [(x0 + w - r + r * np.cos(t), y0 + r + r * np.sin(t)) for t in a] + [(x0, y0)]


# strokes in units of the letter height, centred on 0, 0
LETTERS = {
    'A': [[(-0.36, -0.5), (0, 0.5), (0.36, -0.5)], [(-0.24, -0.167), (0.24, -0.167)]],
    'B': [[(-0.3, -0.5), (-0.3, 0.5)], bowl(-0.3, 0.03, 0.5, 0.54), bowl(-0.3, -0.5, 0.03, 0.62)],
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    ap.add_argument('letter', choices=sorted(LETTERS))
    ap.add_argument('--x', type=float, required=True)
    ap.add_argument('--y', type=float, required=True)
    ap.add_argument('--height', type=float, default=8.0)
    ap.add_argument('--depth', type=float, default=0.3)
    ap.add_argument('--board', type=float, nargs=2, default=(50.0, 50.0), metavar=('X', 'Y'))
    a = ap.parse_args()
    t = next(dict(t, n=int(t['lib'])) for t in cam.SAFE_TOOLS if t['kind'] == 'vbit')
    layers = max(int(np.ceil(a.depth / t['stepdown'] - 1e-9)), 1)

    prog = cam.Program([
        f'(LABEL - engraves the letter {a.letter} on mold half {a.letter}. Material: GRAPHITE)',
        '(TOOLS - T1 for the light strip, RACK = library rack number:)',
        f'(  T1 = RACK {t["n"]} = {t["name"]} : letter, {a.depth:g} mm deep in {layers} layers)',
        f'(Letter {a.height:g} mm high, middle at X{a.x:g} Y{a.y:g}. Entries ramp at {cam.RAMP_DEG:g} deg. Auto Leveling off.)',
        '(WCS: X0 Y0 = front-left corner of the block, Z0 = top face, pour edge at the back, same as the mold file)',
    ])
    prog.tool(t, f'LETTER {a.letter} - RACK {t["n"]}')
    for stroke in LETTERS[a.letter]:
        xy = np.array(stroke) * a.height + [a.x, a.y]
        for n in range(layers):
            z0, z = -a.depth * n / layers, -a.depth * (n + 1) / layers
            prog.path(np.c_[xy, np.full(len(xy), z)], t['feed'], t['plunge'], lambda x, y, z0=z0: z0)
    prog.finish(a.out, a.board)
    print(f'{a.out}: letter {a.letter}, {prog.minutes:.1f} min')


if __name__ == '__main__':
    main()
