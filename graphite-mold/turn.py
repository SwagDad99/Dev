"""Turn the part in the mold plane before building the mold, to fit it on a smaller block.

Usage:  python turn.py HEIGHTS.npz OUT.npz --deg 9

Rotates the heightfield from heights.py / texture.py by DEG degrees counter-clockwise in model X/Z
(the side view the mold halves see; positive tips the muzzle of a pistol up), resampling it on a grid
of the same spacing. Logo areas saved by texture.py (for the V-bit pass) are turned with it.
Run it after texture.py, since texture.py's panel and logo positions are in the unturned model.
"""
import argparse
import numpy as np
from scipy import ndimage as ndi


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('heights')
    ap.add_argument('out')
    ap.add_argument('--deg', type=float, required=True)
    a = ap.parse_args()

    hf = dict(np.load(a.heights))
    xs, zs, yc = hf['xs'], hf['zs'], float(hf['yc'])
    step = xs[1] - xs[0]
    hit = np.isfinite(hf['ymin']) & np.isfinite(hf['ymax'])
    Z, X = np.meshgrid(zs, xs, indexing='ij')
    cx, cz = X[hit].mean(), Z[hit].mean()
    t = np.radians(a.deg)
    c, s = np.cos(t), np.sin(t)
    rot = lambda x, z: (cx + c * (x - cx) - s * (z - cz), cz + s * (x - cx) + c * (z - cz))

    px, pz = rot(X[hit], Z[hit])
    nxs = np.arange(px.min() - 2 * step, px.max() + 2 * step, step)
    nzs = np.arange(pz.min() - 2 * step, pz.max() + 2 * step, step)
    NZ, NX = np.meshgrid(nzs, nxs, indexing='ij')
    # source point of each new cell: turn back by -DEG
    sx = cx + c * (NX - cx) + s * (NZ - cz)
    sz = cz - s * (NX - cx) + c * (NZ - cz)
    ci = (sx - xs[0]) / step
    ri = (sz - zs[0]) / (zs[1] - zs[0])
    inside = ndi.map_coordinates(hit.astype(np.float32), [ri, ci], order=1, cval=0.0) > 0.5
    out = dict(hf)
    for k in ('ymin', 'ymax'):
        filled = np.where(hit, hf[k], yc)
        v = ndi.map_coordinates(filled, [ri, ci], order=1, cval=yc)
        out[k] = np.where(inside, v, np.nan)
    out['xs'], out['zs'] = nxs, nzs
    if 'detail' in hf:
        boxes = []
        for side, x0, x1, z0, z1 in hf['detail']:
            qx, qz = rot(np.array([x0, x1, x1, x0]), np.array([z0, z0, z1, z1]))
            boxes.append([side, qx.min(), qx.max(), qz.min(), qz.max()])
        out['detail'] = np.array(boxes)
    np.savez(a.out, **out)
    print(f'turned {a.deg:g} deg: part {np.ptp(px):.1f} x {np.ptp(pz):.1f} mm (was '
          f'{np.ptp(X[hit]):.1f} x {np.ptp(Z[hit]):.1f})')


if __name__ == '__main__':
    main()
