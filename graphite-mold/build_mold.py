"""Build the two halves of a split pour mold from a heightfield (see heights.py).

Usage:  python build_mold.py HEIGHTS.npz OUTDIR [--scale auto|0.65] [options]

Writes to OUTDIR:
  Mold_Half_A.stl   half A, parting face up, with vents
  Mold_Half_B.stl   half B, already flipped so its parting face is up (cut face-up, flip onto A)
  layout.json       scale, pins, vents and work region, read by cam.py

Mold coordinates (both halves, as cut on the machine): X/Y across the board,
X0 Y0 = front-left corner, Z0 = top face. The pour edge is the back edge (Y = board depth).
In the assembled mold the parting plane is Z=0, half A below, half B above.
"""
import argparse
import json
import os
import numpy as np
import trimesh
from manifold3d import Manifold, Mesh

def pin_layout(bx, by, inset=10.0):
    """Four pins in from the corners; the back-right one sits 10 mm lower so the halves only fit one way.
    On the default 100 x 100 board: (10,10), (90,10), (10,90), (90,80)."""
    return [(inset, inset), (bx - inset, inset), (inset, by - inset), (bx - inset, by - inset - 10)]   # the odd one out


def parse():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('heights')
    ap.add_argument('outdir')
    ap.add_argument('--scale', default='auto', help="model scale, or 'auto' = largest 0.05 step that fits (default)")
    ap.add_argument('--board', type=float, default=100.0, help='square board size, mm (default 100)')
    ap.add_argument('--board-x', type=float, help='board width (X) if not square, mm')
    ap.add_argument('--board-y', type=float, help='board depth (Y, toward the pour edge) if not square, mm')
    ap.add_argument('--thickness', type=float, default=7.9, help='thickness of each half, mm (default 7.9)')
    ap.add_argument('--min-floor', type=float, default=1.8, help='material left under the cavity, mm (default 1.8)')
    ap.add_argument('--ybase', type=float, default=68.0, help='Y of the part base, toward the pour edge (default 68)')
    ap.add_argument('--pins', choices=['corners', 'auto'], default='corners',
                    help="corners: 4 pins near the board corners (default); auto: 4 pins spread out in the free "
                         "space around the part, for blocks cut as small as the part allows")
    ap.add_argument('--gating', choices=['auto', 'direct', 'runner'], default='auto',
                    help='direct: funnel straight from the pour edge into the base; runner: centre sprue + runner '
                         'bar + one gate per foot; auto (default): direct when the part has one foot')
    ap.add_argument('--pins-from', help='reuse the half-A pin positions from an earlier layout.json, '
                                       'so halves already cut still line up')
    ap.add_argument('--pin-wall', type=float, default=2.5, help='--pins auto: wood/graphite kept around each pin hole, mm')
    ap.add_argument('--pin-inset', type=float, default=10.0, help='pin centres this far in from the board edges, mm (default 10)')
    ap.add_argument('--base-band', type=float, default=0.6,
                    help='how far up from the lowest point counts as the base the gates feed, mm (default 0.6); '
                         'raise it for a slanted base')
    ap.add_argument('--pin-d', type=float, default=4.1, help='alignment pin hole diameter, mm (default 4.1: 4 mm pins slide in)')
    ap.add_argument('--pin-depth', type=float, default=10.0, help='alignment pin hole depth, mm (default 10: half of a 20 mm pin)')
    ap.add_argument('--feeder-d', nargs=2, type=float, default=[6.0, 13.0], metavar=('D_PART', 'D_EDGE'),
                    help='direct pour: funnel diameter where it meets the part and at the pour edge, mm '
                         '(default 6 13). To feed shrinkage, make D_PART about as thick as the section it feeds '
                         'and the funnel volume about a third of the part')
    ap.add_argument('--vent-w', type=float, default=1.2, help='vent width, mm (default 1.2)')
    ap.add_argument('--vent-d', type=float, default=0.4, help='vent depth, mm (default 0.4)')
    return ap.parse_args()


def segments(mask):
    d = np.diff(np.r_[0, mask.astype(int), 0])
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


def auto_pins(BX, BY, MX, MY, cavity, a, cx, ry0, ry1, gate_x, vents, step=0.25):
    """Spread 4 pins over the free board area, clear of the cavity, gating and vents."""
    from scipy.ndimage import distance_transform_edt
    gx = np.arange(step / 2, BX, step)
    gy = np.arange(step / 2, BY, step)
    GX, GY = np.meshgrid(gx, gy)
    blocked = np.zeros(GX.shape, bool)
    # cavity: nearest heightfield sample for each board cell
    ci = np.clip(np.searchsorted(MX, gx), 0, len(MX) - 1)
    ri = np.clip(np.searchsorted(-MY, -gy), 0, len(MY) - 1)
    inside = (gx >= MX.min()) & (gx <= MX.max())
    insy = (gy >= MY.min()) & (gy <= MY.max())
    blocked |= cavity[np.ix_(ri, ci)] & insy[:, None] & inside[None, :]
    def rect(x0, x1, y0, y1):
        return (GX >= x0) & (GX <= x1) & (GY >= y0) & (GY <= y1)
    fr = max(a.feeder_d) / 2
    blocked |= rect(cx - fr, cx + fr, min(ry0, a.ybase), BY)                   # sprue / funnel
    if ry1 > ry0:
        blocked |= rect(min(gate_x + [cx]) - 2, max(gate_x + [cx]) + 2, ry0, ry1)  # runner
        for g in gate_x:
            blocked |= rect(g - 2, g + 2, a.ybase - a.base_band - 0.6, ry1)
    hv = a.vent_w / 2
    for v in vents:
        for (xa, ya), (xb, yb) in zip(v[:-1], v[1:]):
            blocked |= rect(min(xa, xb) - hv, max(xa, xb) + hv, min(ya, yb) - hv, max(ya, yb) + hv)
    r = a.pin_d / 2
    ok = distance_transform_edt(~blocked) * step >= r + a.pin_wall
    ok &= (GX >= r + 1.5) & (GX <= BX - r - 1.5) & (GY >= r + 1.5) & (GY <= BY - r - 1.5)
    cand = np.c_[GX[ok], GY[ok]]
    if len(cand) < 4:
        raise SystemExit('--pins auto: not enough free space for 4 pins; make the board bigger')
    mid = cand.mean(0)
    pins = [cand[np.argmax(np.hypot(*(cand - mid).T))]]
    while len(pins) < 4:                      # farthest-point sampling: spread them out
        d = np.min([np.hypot(*(cand - p).T) for p in pins], axis=0)
        pins.append(cand[np.argmax(d)])
    pins = [(round(float(x), 2), round(float(y), 2)) for x, y in pins]
    mirrored = sorted((round(BX - x, 1), round(y, 1)) for x, y in pins)
    if mirrored == sorted((round(x, 1), round(y, 1)) for x, y in pins):
        print('warning: auto pin pattern is mirror-symmetric; the halves could go together two ways')
    return pins


def to_manifold(tm):
    tm = trimesh.Trimesh(tm.vertices, tm.faces, process=True)
    return Manifold(Mesh(vert_properties=np.asarray(tm.vertices, np.float32),
                         tri_verts=np.asarray(tm.faces, np.uint32)))


def to_trimesh(mf):
    m = mf.to_mesh()
    return trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)


def box(x0, x1, y0, y1, z0, z1):
    return Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def cone_y(y0, y1, r0, r1, x, z=0.0):      # cone along +Y from y0 (radius r0) to y1 (radius r1)
    return Manifold.cylinder(y1 - y0, r0, r1, 64).rotate([-90, 0, 0]).translate([x, y0, z])


def cyl_z(x, y, r, z0, z1):
    return Manifold.cylinder(z1 - z0, r, r, 48).translate([x, y, z0])


def union(parts):
    out = parts[0]
    for p in parts[1:]:
        out = out + p
    return out


def heightfield_solid(MX, MY, depth, sign):
    """Closed solid from z = -sign*depth up to z = sign*1 (1 mm past the parting plane)."""
    ny, nx = depth.shape
    X, Y = np.meshgrid(MX, MY)
    bot = np.c_[X.ravel(), Y.ravel(), (-sign * depth).ravel()]
    top = np.c_[X.ravel(), Y.ravel(), np.full(nx * ny, sign * 1.0)]
    V = np.vstack([bot, top])
    off = nx * ny
    idx = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()
    F = [np.c_[a, b, c], np.c_[a, c, d], np.c_[a + off, c + off, b + off], np.c_[a + off, d + off, c + off]]
    ring = np.r_[idx[0, :], idx[1:, -1], idx[-1, -2::-1], idx[-2:0:-1, 0]]
    r2 = np.roll(ring, -1)
    F += [np.c_[ring, r2, r2 + off], np.c_[ring, r2 + off, ring + off]]
    tm = trimesh.Trimesh(V, np.vstack(F), process=True)
    trimesh.repair.fix_normals(tm)
    return to_manifold(tm)


def main():
    a = parse()
    hf = np.load(a.heights)
    xs, zs, yc = hf['xs'], hf['zs'], float(hf['yc'])
    hit = np.isfinite(hf['ymax']) & np.isfinite(hf['ymin'])
    BX, BY, T = a.board_x or a.board, a.board_y or a.board, a.thickness
    PINS_A = pin_layout(BX, BY, a.pin_inset)
    halfdepth = max(np.nanmax(yc - hf['ymin']), np.nanmax(hf['ymax'] - yc))

    cols = np.where(hit.any(0))[0]
    rows = np.where(hit.any(1))[0]
    z_base = zs[rows[0]]
    zs = zs - z_base                           # part base (lowest point) at z = 0
    xspan = xs[cols[-1]] - xs[cols[0]]
    zspan = zs[rows[-1]] - zs[rows[0]]
    if a.scale == 'auto':
        fit = min((T - a.min_floor) / halfdepth,              # cavity depth vs. board thickness
                  (BX - 2 * 20) / xspan,                       # stay inside the pin holes / vents
                  (a.ybase - 20) / zspan, 1.0)
        S = np.floor(fit / 0.05 + 1e-9) * 0.05
    else:
        S = float(a.scale)
    print(f'scale {S:.3f}  (part {xspan:.1f} x {zspan:.1f} mm, half depth {halfdepth:.2f} mm at full size)')

    xm = (xs[cols[0]] + xs[cols[-1]]) / 2
    MX = BX / 2 + S * (xs - xm)                 # mold X per column
    MY = a.ybase - S * zs                      # mold Y per row (part base at ybase)
    dA = np.nan_to_num(S * (yc - hf['ymin']), nan=0.0)
    dB = np.nan_to_num(S * (hf['ymax'] - yc), nan=0.0)
    for d in (dA, dB):
        np.clip(d, 0, T - a.min_floor, out=d)
    print(f'max cavity depth A/B {dA.max():.2f} / {dB.max():.2f} mm, floor {T - max(dA.max(), dB.max()):.2f} mm')

    # --- feet: where the part touches its base (first 0.6 mm of height) -> one gate per foot ---
    base_rows = hit[(zs >= -1e-9) & (zs <= a.base_band)].any(0)
    feet = [(MX[s], MX[e - 1]) for s, e in segments(base_rows) if MX[e - 1] - MX[s] >= 1.0]
    if not feet:
        feet = [(MX[cols[0]], MX[cols[-1]])]
    gate_x = [(l + r) / 2 for l, r in feet]
    print('feet (mold X):', [(round(float(l), 1), round(float(r), 1)) for l, r in feet])

    # --- gating, symmetric about the parting plane (cut into both halves) ---
    direct = a.gating == 'direct' or (a.gating == 'auto' and len(gate_x) == 1)
    gy0 = a.ybase - S * a.base_band - 0.6
    if direct:
        # pour straight into the base: a funnel from the pour edge down into the middle of the foot
        cx = gate_x[0]
        ry0 = ry1 = gy0
        gating = cone_y(gy0, BY + 0.5, a.feeder_d[0] / 2, a.feeder_d[1] / 2, cx)
        fv = np.pi * (BY + 0.5 - gy0) / 12 * (a.feeder_d[0] ** 2 + a.feeder_d[0] * a.feeder_d[1] + a.feeder_d[1] ** 2)
        pv = S ** 3 * np.nansum(np.where(hit, hf['ymax'] - hf['ymin'], 0)) * (xs[1] - xs[0]) * (hf['zs'][1] - hf['zs'][0])
        print(f'feeder {BY - gy0:.1f} mm long, {fv / 1000:.2f} cm3 = {100 * fv / pv:.0f}% of the part ({pv / 1000:.2f} cm3)')
    else:
        cx = BX / 2
        ry0, ry1 = a.ybase + 4, a.ybase + 8
        gating = [cone_y(a.ybase + 6, BY + 0.5, 3.0, 6.5, cx),                          # tapered sprue / pour cup
                  box(min(gate_x + [cx]) - 2, max(gate_x + [cx]) + 2, ry0, ry1, -2.5, 2.5)]  # runner bar
        gating += [box(g - 2, g + 2, gy0, ry0 + 0.5, -1.25, 1.25) for g in gate_x]          # gates
        gating = union(gating)
    print('gating:', f'direct pour into the base at X {cx:.1f}' if direct else f'centre sprue + runner, gates at X {[round(float(g), 1) for g in gate_x]}')

    # --- vents (half A only): polylines that start off the board edge and run into the cavity ---
    def tip(col):
        zz = zs[hit[:, col]]
        return MX[col], a.ybase - S * np.median(zz)     # median: always on a real part of the cavity
    lx, ly = tip(cols[0])
    rx, ry = tip(cols[-1])
    sprue_clear = max(a.feeder_d) / 2 + 3.0
    vlx = min(feet[0][0] - 5.0, cx - sprue_clear)
    vrx = max(feet[-1][1] + 5.0, cx + sprue_clear)
    # outer corners of the base, read from the cavity itself (a slanted base has no flat row to aim at)
    band = hit & (zs[:, None] <= a.base_band + 1.0)
    bz, bc = np.nonzero(band)
    li, ri_ = np.argmin(MX[bc]), np.argmax(MX[bc])
    lfx, lfy = MX[bc[li]], a.ybase - S * zs[bz[li]] - 0.5      # a little inside the corner
    rfx, rfy = MX[bc[ri_]], a.ybase - S * zs[bz[ri_]] - 0.5
    vents = [[(-2.0, ly), (lx + 0.5, ly)],                       # left tip -> left edge
             [(BX + 2.0, ry), (rx - 0.5, ry)],                    # right tip -> right edge
             [(vlx, BY + 2.0), (vlx, lfy), (lfx + 0.6, lfy)],     # outer left corner of the base -> pour edge
             [(vrx, BY + 2.0), (vrx, rfy), (rfx - 0.6, rfy)]]     # outer right corner of the base -> pour edge
    hv = a.vent_w / 2
    vbars = []
    for v in vents:
        for (xa, ya), (xb, yb) in zip(v[:-1], v[1:]):
            vbars.append(box(min(xa, xb) - hv, max(xa, xb) + hv, min(ya, yb) - hv, max(ya, yb) + hv, -a.vent_d, 0.5))
    vent_solid = union(vbars)

    if a.pins_from:
        PINS_A = [tuple(p) for p in json.load(open(a.pins_from))['halves']['A']['pins']]
    elif a.pins == 'auto':
        PINS_A = auto_pins(BX, BY, MX, MY, (dA > 0) | (dB > 0), a, cx, ry0, ry1, gate_x, vents)

    pr = a.pin_d / 2
    pinsA = union([cyl_z(x, y, pr, -a.pin_depth, 0.5) for x, y in PINS_A])
    pinsB = union([cyl_z(x, y, pr, -0.5, a.pin_depth) for x, y in PINS_A])

    A = box(0, BX, 0, BY, -T, 0) - heightfield_solid(MX, MY, dA, +1) - gating - vent_solid - pinsA
    Bh = box(0, BX, 0, BY, 0, T) - heightfield_solid(MX, MY, dB, -1) - gating - pinsB

    os.makedirs(a.outdir, exist_ok=True)
    ma = to_trimesh(A)
    ma.apply_translation([0, 0, T])                                     # parting face up at Z = T
    mb = to_trimesh(Bh)
    mb.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [0, 1, 0]))
    mb.apply_translation([BX, 0, T])                                     # flipped: parting face up, X mirrored
    for name, mesh in [('Mold_Half_A', ma), ('Mold_Half_B', mb)]:
        mesh.export(os.path.join(a.outdir, f'{name}.stl'))
        print(f'{name}.stl  bounds {mesh.bounds.round(2).tolist()}  watertight {mesh.is_watertight}')

    # work region for CAM: the cavity + gating, padded; vents are traced separately
    x_lo = min(MX[cols[0]], cx - 7) - 4
    x_hi = max(MX[cols[-1]], cx + 7) + 4
    y_lo = a.ybase - S * zs[rows[-1]] - 4
    mirror = lambda pts: [[BX - x, y] for x, y in pts]
    # areas to finish with the fine V-bit (logos from texture.py), in board coordinates per half
    detail = dict(A=[], B=[])
    for side, x0, x1, z0, z1 in (hf['detail'] if 'detail' in hf else []):
        bx = sorted([BX / 2 + S * (x0 - xm), BX / 2 + S * (x1 - xm)])
        by = sorted([a.ybase - S * (z0 - z_base), a.ybase - S * (z1 - z_base)])
        if side == 0:
            detail['A'].append([float(bx[0]), float(bx[1]), float(by[0]), float(by[1])])
        else:
            detail['B'].append([float(BX - bx[1]), float(BX - bx[0]), float(by[0]), float(by[1])])
    layout = dict(
        scale=float(S), board_x=BX, board_y=BY, thickness=T, ybase=a.ybase,
        pin_d=a.pin_d, pin_depth=a.pin_depth, vent_w=a.vent_w, vent_d=a.vent_d,
        region=[float(max(x_lo, -1)), float(min(x_hi, BX + 1)), float(max(y_lo, 0)), BY + 3.0],
        halves=dict(A=dict(pins=[list(p) for p in PINS_A], vents=[[list(map(float, p)) for p in v] for v in vents],
                           detail=detail['A']),
                    B=dict(pins=mirror(PINS_A), vents=[], detail=detail['B'])),
        gates_x=[float(g) for g in gate_x], tips=[[float(lx), float(ly)], [float(rx), float(ry)]],
    )
    with open(os.path.join(a.outdir, 'layout.json'), 'w') as f:
        json.dump(layout, f, indent=2)
    print('pins A', [tuple(map(float, p)) for p in PINS_A], '| gates X', [round(float(g), 1) for g in gate_x],
          '| tips', [(round(float(lx), 1), round(float(ly), 1)), (round(float(rx), 1), round(float(ry), 1))])


if __name__ == '__main__':
    main()
