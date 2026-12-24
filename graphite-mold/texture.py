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

Logo (e.g. the SwagDad gnome), raised on the casting like the coin relief:
  --logo IMG CX CZ HEIGHT            image on black, centred at CX, CZ (model mm), HEIGHT mm tall
  --logo-angle 0                     tilt, degrees (positive leans the top toward +X, as --panel)
  --logo-base 0.15 --logo-tone 0.25  silhouette raised BASE mm, light areas up to BASE+TONE more
  --logo-side A                      A, B or AB; side B is mirrored so it reads right on the casting
  --logo-clear 0.6                   smooth margin around the logo where the checkering is left out
                                     (0 runs the checkering right up to the logo)
The logo's area is saved in the heights file; build_mold.py passes it on and cam.py finishes it with
the 0.1 mm V-bit as a third tool (T3), since the 1 mm ball cannot form detail that small.
The panel is optional, so a logo can go anywhere (e.g. the flat of the slide).

  --erase-circle CX CZ R SIDES       smooth away a feature the model already has (e.g. the 1911's
                                     grip medallion) before texturing: the surface inside the circle is
                                     replaced by a smooth fit to the ring just outside it
"""
import argparse
import numpy as np


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('heights')
    ap.add_argument('out')
    ap.add_argument('--panel', nargs=5, type=float, metavar=('CX', 'CZ', 'ANGLE', 'HALF_W', 'HALF_L'))
    ap.add_argument('--corner', type=float, default=1.5, help='panel corner radius, mm')
    ap.add_argument('--keep-diamond', nargs=4, type=float, action='append', default=[], metavar=('U', 'V', 'HW', 'HL'))
    ap.add_argument('--keep-circle', nargs=3, type=float, action='append', default=[], metavar=('U', 'V', 'R'))
    ap.add_argument('--pitch', type=float, default=0.9)
    ap.add_argument('--depth', type=float, default=0.25)
    ap.add_argument('--angle-lines', type=float, default=45.0)
    ap.add_argument('--border', type=float, default=0.5)
    ap.add_argument('--sides', default='AB')
    ap.add_argument('--preview')
    ap.add_argument('--erase-circle', nargs=4, action='append', default=[], metavar=('CX', 'CZ', 'R', 'SIDES'))
    ap.add_argument('--logo', nargs=4, metavar=('IMG', 'CX', 'CZ', 'HEIGHT'))
    ap.add_argument('--logo-angle', type=float, default=0.0)
    ap.add_argument('--logo-base', type=float, default=0.15)
    ap.add_argument('--logo-tone', type=float, default=0.25)
    ap.add_argument('--logo-side', default='A')
    ap.add_argument('--logo-clear', type=float, default=0.6)
    a = ap.parse_args()
    if not a.panel and not a.logo and not a.erase_circle:
        ap.error('give --panel, --logo and/or --erase-circle')

    hf = dict(np.load(a.heights))
    xs, zs = hf['xs'], hf['zs']
    X, Z = np.meshgrid(xs, zs)
    yc = float(hf['yc'])
    for ecx, ecz, er, sides in a.erase_circle:
        erase_circle(hf, X, Z, yc, float(ecx), float(ecz), float(er), sides)
    raise_ = None
    if a.logo:
        raise_, logo_mask = logo_relief(a, X, Z)
        print(f'logo {a.logo[0]}: {a.logo[3]} mm tall on side(s) {a.logo_side}, '
              f'{max(m.sum() for m in logo_mask.values()) * (xs[1] - xs[0]) * (zs[1] - zs[0]):.0f} mm2')
        # remember where the logo is so cam.py can finish it with the fine V-bit (T3)
        for side, m in logo_mask.items():
            if not m.any():
                continue
            pad = 0.6
            xx, zz = X[m], Z[m]
            box = [0.0 if side == 'A' else 1.0, xx.min() - pad, xx.max() + pad, zz.min() - pad, zz.max() + pad]
            prev = hf.get('detail', np.zeros((0, 5)))
            hf['detail'] = np.vstack([prev, box])
    if not a.panel:
        apply(hf, None, raise_, a, yc)
        np.savez(a.out, **hf)
        if a.logo:
            preview(a, hf, xs, zs, yc, float(a.logo[1]), float(a.logo[2]), float(a.logo[3]) * 0.8)
        return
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
    logo_keep = {}
    if a.logo:                   # the checkering stops at the logo, on the logo's side only
        from scipy.ndimage import binary_dilation
        cl = int(round(a.logo_clear / (xs[1] - xs[0])))
        logo_keep = {s_: binary_dilation(m, iterations=cl) if cl else m for s_, m in logo_mask.items()}

    g = np.radians(a.angle_lines)
    p1 = u * np.cos(g) + v * np.sin(g)
    p2 = -u * np.cos(g) + v * np.sin(g)
    tri = lambda p: np.abs((p / a.pitch) % 1 - 0.5) * 2          # 0 on a groove line, 1 midway
    lower = a.depth * (1 - np.minimum(tri(p1), tri(p2)))         # 0 at pyramid tips, DEPTH in the grooves
    lower = {side: np.where(mask & ~logo_keep[side] if side in logo_keep else mask, lower, 0.0)
             for side in 'AB'}

    apply(hf, lower, raise_, a, yc)
    np.savez(a.out, **hf)
    print(f'checkered {mask.sum() * (xs[1] - xs[0]) * (zs[1] - zs[0]):.0f} mm2 per side on side(s) {a.sides}, '
          f'pitch {a.pitch} mm, depth {a.depth} mm')
    preview(a, hf, xs, zs, yc, cx, cz, hl + 3)


def erase_circle(hf, X, Z, yc, cx, cz, r, sides, ring=1.2):
    """Replace the part surface inside a circle with a quadratic fitted to the ring around it."""
    d = np.hypot(X - cx, Z - cz)
    inside, band = d <= r, (d > r) & (d <= r + ring)
    for side in sides.upper():
        key = 'ymin' if side == 'A' else 'ymax'
        y = hf[key]
        ok = band & np.isfinite(y)
        if ok.sum() < 20 or not np.isfinite(y[inside]).all():
            raise SystemExit(f'--erase-circle {cx} {cz} {r}: circle is not fully on the part (side {side})')
        u, v = X - cx, Z - cz
        basis = lambda m: np.c_[np.ones(m.sum()), u[m], v[m], u[m] ** 2, u[m] * v[m], v[m] ** 2]
        coef = np.linalg.lstsq(basis(ok), y[ok], rcond=None)[0]
        old = y[inside].copy()
        y[inside] = basis(inside) @ coef
        print(f'erased circle at {cx}, {cz} r {r} on side {side}: moved up to {np.abs(old - y[inside]).max():.2f} mm')


def apply(hf, lower, raise_, a, yc):
    """Move the part surface: LOWER (checkering) toward the centre on a.sides, RAISE_ (logo) outward on a.logo_side."""
    for side in 'AB':
        off = np.zeros_like(hf['ymin'])
        if lower is not None and side in a.sides.upper():
            off -= lower[side]
        if raise_ is not None and side in a.logo_side.upper():
            off += raise_[side]
        if not off.any():
            continue
        if side == 'A':   # A side surface is ymin: outward is -Y
            hf['ymin'] = np.where(np.isfinite(hf['ymin']), np.minimum(hf['ymin'] - off, yc), hf['ymin'])
        else:
            hf['ymax'] = np.where(np.isfinite(hf['ymax']), np.maximum(hf['ymax'] + off, yc), hf['ymax'])


def logo_relief(a, X, Z):
    """Height (mm, outward) of the logo on the grid, for each side, and its footprint."""
    from PIL import Image
    from scipy import ndimage as ndi
    img, cx, cz, height = a.logo[0], float(a.logo[1]), float(a.logo[2]), float(a.logo[3])
    g = np.asarray(Image.open(img).convert('L'), np.float32)
    # silhouette: everything that is not the black background touching the image border
    dark = g < 14
    lab, _ = ndi.label(dark)
    bg = np.setdiff1d(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])), [0])
    sil = ~np.isin(lab, bg)
    sil = ndi.binary_opening(ndi.binary_closing(sil, np.ones((5, 5))), np.ones((5, 5)))
    sil = ndi.binary_fill_holes(sil)
    ys, xs_ = np.nonzero(sil)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs_.min(), xs_.max()
    lum = np.clip((ndi.gaussian_filter(g / 255.0, 1.6) - 0.02) / 0.9, 0, 1) ** 0.8
    rel = np.where(sil, a.logo_base + a.logo_tone * lum, 0.0)
    mm_per_px = height / (y1 - y0)
    icx, icy = (x0 + x1) / 2, (y0 + y1) / 2
    t = np.radians(a.logo_angle)
    out, foot = {}, {}
    for side, mirror in (('A', 1), ('B', -1)):
        # grid point -> logo frame (mm, image right / up), then -> image pixel
        du = ((X - cx) * np.cos(t) - (Z - cz) * np.sin(t)) * mirror
        dv = (X - cx) * np.sin(t) + (Z - cz) * np.cos(t)
        col = icx + du / mm_per_px
        row = icy - dv / mm_per_px
        # average the image over a grid cell so small features are not aliased
        step = (X[0, 1] - X[0, 0]) / mm_per_px
        sm = ndi.uniform_filter(rel, max(1, int(round(step))))
        out[side] = ndi.map_coordinates(sm, [row, col], order=1, cval=0.0)
        if side in a.logo_side.upper():
            foot[side] = ndi.map_coordinates(sil.astype(np.float32), [row, col], order=1, cval=0.0) > 0.5
    return out, foot


def preview(a, hf, xs, zs, yc, cx, cz, half):
    if a.preview:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.colors import LightSource
        sel_x = np.abs(xs - cx) < half
        sel_z = np.abs(zs - cz) < half
        fig, ax = plt.subplots(1, len(a.sides), figsize=(6 * len(a.sides), 8), squeeze=False)
        for k, side in enumerate(a.sides.upper()):
            d = (yc - hf['ymin']) if side == 'A' else (hf['ymax'] - yc)
            d = d[np.ix_(sel_z, sel_x)]
            dd = np.nan_to_num(d, nan=np.nanmin(d))
            rgb = LightSource(315, 40).shade(dd, cmap=plt.cm.Greys_r, vert_exag=3, blend_mode='soft')
            ax[0, k].imshow(rgb, origin='lower', extent=[xs[sel_x][0], xs[sel_x][-1], zs[sel_z][0], zs[sel_z][-1]])
            ax[0, k].set_title(f'side {side}: part surface')
        plt.savefig(a.preview, dpi=90, bbox_inches='tight')
        print('wrote', a.preview)


if __name__ == '__main__':
    main()
