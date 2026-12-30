"""Cut wider, deeper channels into a mold that is already machined, where a thin part of the casting did not fill.

Usage:  python channel.py OUT.nc A|B SPEC.json [--board 50 50]

SPEC.json (all X/Y as seen on half A; half B is mirrored left to right, so both halves meet when closed):
  {"channels": [{"name": "guard", "width": 1.4, "depth": {"A": 1.2, "B": 0.8}, "points": [[x, y], ...]}],
   "vents":    [{"name": "guard", "half": "A", "depth": 0.15, "points": [[x, y], ...]}]}

Bit: #406 (1.0 mm corn), 0.1 mm layers, same feeds as the conservative files. Each layer goes out along one side of the
channel and back along the other. The channel narrows towards the bottom, so the casting pulls out.
"""
import argparse
import json
import numpy as np
import cam


def offset(p, d):
    """Shift a polyline sideways by d (left of its direction)."""
    t = np.gradient(p, axis=0)
    t /= np.linalg.norm(t, axis=1)[:, None]
    return p + d * np.c_[-t[:, 1], t[:, 0]]


def resample(p, step=0.2):
    p = np.array(p, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    u = np.linspace(0, s[-1], max(int(np.ceil(s[-1] / step)), 2) + 1)
    return np.c_[np.interp(u, s, p[:, 0]), np.interp(u, s, p[:, 1])]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    ap.add_argument('half', choices=['A', 'B'])
    ap.add_argument('spec')
    ap.add_argument('--board', type=float, nargs=2, default=(50.0, 50.0), metavar=('X', 'Y'))
    ap.add_argument('--only', nargs='+', metavar='NAME', help='cut only the channels and vents with these names')
    a = ap.parse_args()
    spec = json.load(open(a.spec))
    if a.only:
        spec = {k: [c for c in v if c['name'] in a.only] for k, v in spec.items()}
        if not any(spec.values()):
            ap.error('--only matches nothing in the spec')
    t = next(dict(t, n=int(t['lib'])) for t in cam.SAFE_TOOLS if t['lib'] == '406')
    r, step = t['r'], 0.1

    def place(p):
        return np.c_[a.board[0] - p[:, 0], p[:, 1]] if a.half == 'B' else p

    vents = [v for v in spec.get('vents', []) if v['half'] == a.half]
    prog = cam.Program([
        f'(CHANNEL REPAIR - mold half {a.half}. Material: GRAPHITE. The mold must already be cut)',
        '(TOOLS - T1 for the light strip, RACK = library rack number:)',
        f'(  T1 = RACK {t["n"]} = {t["name"]} : {step:g} mm layers)',
    ] + [f'(  {c["name"]}: {c["width"]:g} mm wide, {c["depth"][a.half]:g} mm deep)' for c in spec['channels']]
      + [f'(  {v["name"]} vent: {2 * r:g} mm wide, {v["depth"]:g} mm deep)' for v in vents] + [
        f'(Entries ramp at {cam.RAMP_DEG:g} deg. Auto Leveling off, Z0 on the top face.)',
        '(WCS: same X0 Y0 as the mold file, front-left corner of the block BEFORE any edge was faced, pour edge at the back)',
    ])
    prog.tool(t, f'CHANNELS - RACK {t["n"]}')
    for c in spec['channels']:
        mid, depth, half_w = resample(c['points']), c['depth'][a.half], c['width'] / 2 - r
        n = int(np.ceil(depth / step - 1e-9))
        for k in range(1, n + 1):
            z0, z = -depth * (k - 1) / n, -depth * k / n
            side = half_w * np.sqrt(max(1 - (k / n) ** 2, 0))        # rounded towards the bottom
            loop = np.r_[offset(mid, side), offset(mid, -side)[::-1], offset(mid[:2], side)[:1]] if side > 0.02 else mid
            loop = place(loop)
            prog.path(np.c_[loop, np.full(len(loop), z)], t['feed'], t['plunge'], lambda x, y, z0=z0: z0)
    for v in vents:
        n = int(np.ceil(v['depth'] / step - 1e-9))
        for k in range(1, n + 1):
            p = place(resample(v['points'], 1.0))
            prog.path(np.c_[p, np.full(len(p), -v['depth'] * k / n)], t['feed'], t['plunge'],
                      lambda x, y, z0=-v['depth'] * (k - 1) / n: z0)
    prog.finish(a.out, a.board)
    print(f'{a.out}: {prog.minutes:.1f} min')


if __name__ == '__main__':
    main()
