"""Add checkering to a panel of the part, e.g. 1911 grip panels, before building the mold.

Usage:  python texture.py HEIGHTS.npz OUT.npz --panel CX CZ ANGLE HALF_W HALF_L [options]

Works on the heightfield from heights.py, in model X/Z (mm). The panel is a rounded rectangle centred
at CX, CZ, tilted ANGLE degrees (positive leans the top toward +X), HALF_W across and HALF_L along.
Inside it the part's surface gets cut-checkering: V grooves leaving raised pyramids, PITCH apart and
DEPTH deep, on side A, side B or both (the casting's surface is lowered in the grooves, so the mold
gets ridges there and inverted-pyramid pits in between).

  --keep-diamond U V HALF_W HALF_L   leave a smooth diamond (double-diamond grips: one around each
                                     screw); U, V are measured from the panel centre across / along it
  --keep-circle U V R                leave a smooth disc (a medallion)
  --pitch 0.9 --depth 0.25           groove spacing and depth, mm. The 1 mm ball (#206) forms
                                     pits down to about 0.9 mm pitch at 0.25 mm depth; finer fills in
  --angle-lines 45                   groove angle to the panel's long axis, degrees
  --border 0.5                       smooth margin left inside the panel edge, mm
  --sides AB                         which sides of the part to texture
  --preview PNG                      write a picture of the textured panel
"""
import argparse
import numpy as np


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('heights')
    ap.add_argument('out')
    ap.add_argument('--panel', nargs=5, type=float, required=True, metavar=('CX', 'CZ', 'ANGLE', 'HALF_W', 'HALF_L'))
    ap.add_argument('--corner', type=float, default=1.5, help='panel corner radius, mm')
    ap.add_argument('--keep-diamond', nargs=4, type=float, action='append', default=[], metavar=('U', 'V', 'HW', 'HL'))
    ap.add_argument('--keep-circle', nargs=3, type=float, action='append', default=[], metavar=('U', 'V', 'R'))
    ap.add_argument('--pitch', type=float, default=0.9)
    ap.add_argument('--depth', type=float, default=0.25)
    ap.add_argument('--angle-lines', type=float, default=45.0)
    ap.add_argument('--border', type=float, default=0.5)
    ap.add_argument('--sides', default='AB')
    ap.add_argument('--preview')
    a = ap.parse_args()

    hf = dict(np.load(a.heights))
    xs, zs = hf['xs'], hf['zs']
    X, Z = np.meshgrid(xs, zs)
    cx, cz, ang, hw, hl = a.panel
    t = np.radians(ang)
    # panel frame: v along the panel's long axis (tilted by ANGLE from +Z toward +X), u across it
    u = (X - cx) * np.cos(t) - (Z - cz) * np.sin(t)
    v = (X - cx) * np.sin(t) + (Z - cz) * np.cos(t)
    r = a.corner
    qx, qy = np.abs(u) - (hw - a.border - r), np.abs(v) - (hl - a.border - r)
    inside = (np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r) <= 0
    keep = np.zeros_like(inside)
    for du, dv, dhw, dhl in a.keep_diamond:
        keep |= np.abs(u - du) / dhw + np.abs(v - dv) / dhl <= 1
    for du, dv, dr in a.keep_circle:
        keep |= np.hypot(u - du, v - dv) <= dr
    mask = inside & ~keep

    g = np.radians(a.angle_lines)
    p1 = u * np.cos(g) + v * np.sin(g)
    p2 = -u * np.cos(g) + v * np.sin(g)
    tri = lambda p: np.abs((p / a.pitch) % 1 - 0.5) * 2          # 0 on a groove line, 1 midway
    lower = a.depth * (1 - np.minimum(tri(p1), tri(p2)))         # 0 at pyramid tips, DEPTH in the grooves
    lower = np.where(mask, lower, 0.0)

    yc = float(hf['yc'])
    for side in a.sides.upper():
        if side == 'A':   # A side surface is ymin: lowering the surface = moving it toward the centre
            hf['ymin'] = np.where(np.isfinite(hf['ymin']), np.minimum(hf['ymin'] + lower, yc), hf['ymin'])
        else:
            hf['ymax'] = np.where(np.isfinite(hf['ymax']), np.maximum(hf['ymax'] - lower, yc), hf['ymax'])
    np.savez(a.out, **hf)
    print(f'checkered {mask.sum() * (xs[1] - xs[0]) * (zs[1] - zs[0]):.0f} mm2 per side on side(s) {a.sides}, '
          f'pitch {a.pitch} mm, depth {a.depth} mm')

    if a.preview:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.colors import LightSource
        sel_x = np.abs(xs - cx) < hl + 3
        sel_z = np.abs(zs - cz) < hl + 3
        fig, ax = plt.subplots(1, len(a.sides), figsize=(6 * len(a.sides), 8), squeeze=False)
        for k, side in enumerate(a.sides.upper()):
            d = (yc - hf['ymin']) if side == 'A' else (hf['ymax'] - yc)
            d = d[np.ix_(sel_z, sel_x)]
            dd = np.nan_to_num(d, nan=np.nanmin(d))
            rgb = LightSource(315, 40).shade(dd, cmap=plt.cm.Greys_r, vert_exag=3, blend_mode='soft')
            ax[0, k].imshow(rgb, origin='lower', extent=[xs[sel_x][0], xs[sel_x][-1], zs[sel_z][0], zs[sel_z][-1]])
            ax[0, k].set_title(f'side {side}: part surface with checkering')
        plt.savefig(a.preview, dpi=90, bbox_inches='tight')
        print('wrote', a.preview)


if __name__ == '__main__':
    main()
