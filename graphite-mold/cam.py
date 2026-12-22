"""Heightmap CAM for one mold half -> a single Carvera Air NC file (2 tools, or 3 with a logo).

Usage:  python cam.py OUTDIR A|B [--reach 3.0]

  --reach   how far the 1 mm ball can reach below its 1/8" shank (mm). With a long-reach or
            tapered-neck ball, raise it so deep narrow slots get finished to full depth.

Reads OUTDIR/Mold_Half_<H>.stl and OUTDIR/layout.json (from build_mold.py) and writes
  OUTDIR/Mold_Half_<H>_complete.nc
      op 1, T1 3.175 mm (1/8") flat end mill: rough cavity/sprue/runner + helical pin holes
      M6 T2 tool change
      op 2, T2 1.0 mm ball end mill: finish cavity/sprue/runner/gates (+ vents on half A)
      only if layout.json lists detail areas (logos from texture.py) for this half:
        M6 T3 tool change, op 3, T3 0.1 mm 60 deg V-bit: rest-finish the logo detail the ball cannot form
      one M30 at the end
  OUTDIR/sim_<H>.npz   target and simulated surfaces, for preview.py

WCS: X0 Y0 = front-left corner of the board, Z0 = top face of the board.
The pour edge (sprue) is the back edge, Y = board depth.
"""
import argparse
import json
import os
import numpy as np
import trimesh
from scipy.ndimage import maximum_filter1d, minimum_filter, maximum_filter

RES = 0.05                       # heightmap grid, mm
SAFE, CLEAR = 3.0, 1.0           # rapid height / retract height above the board top

# Machine rules carried over from the challenge-coin work on the same Carvera Air:
#  * never plunge straight into material: every entry ramps in at RAMP_DEG or shallower
#    (the coin files ramp 0.1 mm over 3 mm, about 2 degrees); pin holes are helical at the same angle
#  * start each tool with a G0 Z10 safe lift before the first X/Y move
#  * cautious, material-specific depth of cut and feeds; tools named by the rack number in the library
RAMP_DEG = 2.0
SAFE_START = 10.0

# Tools and cutting data per material. Library numbers are Don's tool-rack numbers.
#   #101  1/8in flat end, 2 flute, carbide, 3/8in flute
#   #206  Makera 1 mm ball nose, 2 flute, 1/8in shank, 4 mm flute (#202, 1 mm ball for metal, 3 mm flute, also fits)
#   #304  Makera 60 deg single-flute engraving bit, 0.1 mm tip (the coin's finishing bit; brass ran 100 mm/min)
PROFILES = {
    'wood': dict(
        T1=dict(n=1, lib='101', name='1/8in 3.175mm flat end 2FL carbide', R=3.175 / 2, rpm=10000, feed=800,
                plunge=300, stepdown=0.5, stepover=1.2, stock=0.15),
        T2=dict(n=2, lib='206', name='1mm ball nose 2FL, 4mm flute', r=0.5, reach=3.0, shankR=3.175 / 2,
                rpm=10000, feed=600, plunge=200, stepover=0.18, vent_feed=300),
        T3=dict(n=3, lib='304', name='60deg V-bit 0.1mm tip, 1FL engraving', tip=0.05, half_angle=30,
                rpm=10000, feed=300, plunge=100, stepover=0.08, stepdown=0.2)),
    'graphite': dict(   # first-try values, more cautious than wood until a graphite test cut says otherwise
        T1=dict(n=1, lib='101', name='1/8in 3.175mm flat end 2FL carbide', R=3.175 / 2, rpm=12000, feed=600,
                plunge=200, stepdown=0.3, stepover=1.0, stock=0.15),
        T2=dict(n=2, lib='206', name='1mm ball nose 2FL, 4mm flute', r=0.5, reach=3.0, shankR=3.175 / 2,
                rpm=12000, feed=500, plunge=150, stepover=0.15, vent_feed=250),
        T3=dict(n=3, lib='304', name='60deg V-bit 0.1mm tip, 1FL engraving', tip=0.05, half_angle=30,
                rpm=12000, feed=200, plunge=80, stepover=0.08, stepdown=0.15)),
}
T1, T2, T3 = (dict(PROFILES['wood'][k]) for k in ('T1', 'T2', 'T3'))


def shift(a, dy, dx, fill):
    """out[i, j] = a[i + dy, j + dx], cells shifted in from outside get `fill`."""
    out = np.full_like(a, fill)
    ny, nx = a.shape
    ys, yd = (slice(dy, ny), slice(0, ny - dy)) if dy >= 0 else (slice(0, ny + dy), slice(-dy, ny))
    xs, xd = (slice(dx, nx), slice(0, nx - dx)) if dx >= 0 else (slice(0, nx + dx), slice(-dx, nx))
    out[yd, xd] = a[ys, xs]
    return out


def disk_dilate(a, R):
    """Max of `a` over a disk of radius R: the drop-cutter height of a flat end mill."""
    rp = int(np.ceil(R / RES))
    out = np.full_like(a, -1e9)
    for dy in range(-rp, rp + 1):
        half = np.sqrt(max(R * R - (dy * RES) ** 2, 0)) / RES
        row = maximum_filter1d(a, size=2 * int(np.floor(half)) + 1, axis=1, mode='nearest')
        out = np.maximum(out, shift(row, dy, 0, -1e9))
    return out


def ball_dilate(a, r):
    """Drop-cutter height of a ball end mill of radius r (tip height)."""
    rp = int(np.ceil(r / RES))
    out = np.full_like(a, -1e9)
    for dy in range(-rp, rp + 1):
        for dx in range(-rp, rp + 1):
            d2 = (dx * RES) ** 2 + (dy * RES) ** 2
            if d2 > r * r:
                continue
            out = np.maximum(out, shift(a, dy, dx, -1e9) + np.sqrt(r * r - d2) - r)
    return out


def vbit_dilate(a, tip, half_angle, rmax=0.6):
    """Drop-cutter tip height of a V-bit (flat tip radius `tip`, flank `half_angle` from the axis)."""
    rp = int(np.ceil(rmax / RES))
    k = 1 / np.tan(np.radians(half_angle))
    out = np.full_like(a, -1e9)
    for dy in range(-rp, rp + 1):
        for dx in range(-rp, rp + 1):
            d = np.hypot(dx * RES, dy * RES)
            if d > rmax:
                continue
            out = np.maximum(out, shift(a, dy, dx, -1e9) - k * max(d - tip, 0.0))
    return out


def segments(mask):
    d = np.diff(np.r_[0, mask.astype(int), 0])
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


def simplify(pts, tol=0.003):
    """Drop points that lie on the straight line between their neighbours (3D, within tol)."""
    keep = [0]
    for i in range(1, len(pts) - 1):
        a, b = pts[keep[-1]], pts[i + 1]
        seg = pts[keep[-1]:i + 2]
        ab = b - a
        L = np.linalg.norm(ab)
        if L == 0:
            continue
        if (np.linalg.norm(np.cross(seg - a, ab), axis=1) / L).max() > tol:
            keep.append(i)
    keep.append(len(pts) - 1)
    return pts[keep]


def num(v):
    """Format a coordinate to 3 decimals without printing -0.000."""
    return f'{round(float(v), 3) + 0.0:.3f}'


class Program:
    """Accumulates G-code and a rough run-time estimate."""

    def __init__(self, header, pause=False):
        self.L = list(header) + ['G21', 'G90', 'G94', 'G17']
        self.pause = pause
        self.minutes = 0.0
        self.straight_entries = 0
        self.pos = np.array([0.0, 0.0, SAFE])

    def tool(self, t, banner):
        self.L += ['', f'(===== {banner} =====)', f'(T{t["n"]} = library #{t["lib"]}: {t["name"]})']
        if t['n'] != 1:
            self.rapid(z=SAFE)
            self.L.append('M5')
        self.L.append(f'M6 T{t["n"]}')
        if t['n'] != 1 and self.pause:   # optional pause after the tool is measured, spindle still off, for a paper test
            self.L += [f'(PAUSE FOR PAPER TEST of T{t["n"]}: spindle is OFF. Lay paper on an uncut spot,)',
                       '(jog to about Z1, step down 0.05 mm until the paper just drags. Work Z should read)',
                       '(about 0.1 mm. Do NOT re-zero. If off by more than 0.1 mm, stop the job and check the zero.)',
                       '(Raise to Z10 or higher and remove the paper BEFORE pressing Resume.)',
                       'M600']
        self.L += [f'M3 S{t["rpm"]}', 'G4 S3']
        self.rapid(z=SAFE_START)

    def rapid(self, x=None, y=None, z=None):
        p = self.pos.copy()
        w = []
        for i, (k, v) in enumerate(zip('XYZ', (x, y, z))):
            if v is not None:
                p[i] = v
                w.append(f'{k}{num(v)}')
        self.minutes += np.linalg.norm(p - self.pos) / 3000
        self.pos = p
        self.L.append('G0 ' + ' '.join(w))

    def feed(self, x, y, z, f):
        p = np.array([x, y, z])
        self.minutes += np.linalg.norm(p - self.pos) / f
        self.pos = p
        self.L.append(f'G1 X{num(x)} Y{num(y)} Z{num(z)} F{f:.0f}')

    def path(self, pts, f, plunge, top=None):
        """Cut along pts. `top(x, y)` gives the material height at a point; where the start is buried,
        the tool ramps in along the path at RAMP_DEG (back and forth on short stretches), comes back
        along the ramp at full depth to clear the wedge, then cuts."""
        x, y, z = pts[0]
        if np.hypot(*(self.pos[:2] - [x, y])) > 1e-6 or self.pos[2] < z:
            if self.pos[2] < CLEAR:          # nothing stands above Z0, so hop at CLEAR
                self.rapid(z=CLEAR)
            self.rapid(x, y)
            self.rapid(z=CLEAR)
        ztop = top(x, y) if top else z
        if ztop > z + 0.01:
            self.feed(x, y, min(ztop, CLEAR), plunge)              # down to the material surface
            self.ramp_in(pts, ztop, plunge)
        else:
            self.feed(x, y, z, plunge)
        for x, y, z in pts[1:]:
            self.feed(x, y, z, f)
        self.rapid(z=CLEAR)

    def ramp_in(self, pts, ztop, f):
        slope = np.tan(np.radians(RAMP_DEG))
        seg = np.linalg.norm(np.diff(pts[:, :2], axis=0), axis=1)
        s = np.r_[0, np.cumsum(seg)]
        total = s[-1]
        if total < 0.3:                          # no room to ramp (tool-sized pocket): slow straight entry
            self.feed(*pts[0], f / 2)
            self.straight_entries += 1
            return
        need = (ztop - pts[:, 2].min()) / slope       # ramp length to reach the deepest point
        if total >= need:
            # ramp forward until at depth, then come back along the ramp at full depth
            k = int(np.searchsorted(s, need)) if need < total else len(pts) - 1
            for i in range(1, k + 1):
                self.feed(pts[i][0], pts[i][1], max(ztop - slope * s[i], pts[i][2]), f)
            for i in range(k - 1, -1, -1):
                self.feed(*pts[i], f)
            return
        zc, legs, forward = ztop, 0, True             # short stretch: back and forth at the same slope
        while zc > pts[:, 2].min() and legs < 40:
            order = range(1, len(pts)) if forward else range(len(pts) - 2, -1, -1)
            prev = 0 if forward else len(pts) - 1
            for i in order:
                zc -= slope * abs(s[i] - s[prev])
                self.feed(pts[i][0], pts[i][1], max(zc, pts[i][2]), f)
                prev = i
            legs += 1
            forward = not forward
        if not forward:                               # ended at the far end: come back at full depth
            for i in range(len(pts) - 2, -1, -1):
                self.feed(*pts[i], f)
        if zc > pts[:, 2].min():
            self.feed(*pts[0], f / 2)
            self.straight_entries += 1

    def helix_hole(self, px, py, d, depth, R, f):
        hr = (d - 2 * R) / 2
        self.rapid(z=SAFE)
        self.rapid(px + hr, py)
        self.rapid(z=CLEAR)
        self.feed(px + hr, py, 0.0, f)
        z = 0.0
        pitch = 2 * np.pi * hr * np.tan(np.radians(RAMP_DEG))      # helix at the ramp angle
        while z > -depth + 1e-9:
            z = max(z - pitch, -depth)
            self.L.append(f'G2 X{num(px + hr)} Y{num(py)} Z{num(z)} I{num(-hr)} J0 F{f}')
            self.minutes += np.hypot(2 * np.pi * hr, pitch) / f
        self.L.append(f'G2 X{num(px + hr)} Y{num(py)} I{num(-hr)} J0 F{f}')   # clean-up circle at depth
        self.minutes += 2 * np.pi * hr / f
        self.feed(px, py, -depth, f)
        self.rapid(z=SAFE)

    def finish(self, path):
        self.L += ['', '(===== END =====)']
        self.rapid(z=SAFE)
        self.L += ['M5', 'G0 X0 Y0', 'M30']
        with open(path, 'w') as fh:
            fh.write('\n'.join(self.L) + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('outdir')
    ap.add_argument('half', choices=['A', 'B', 'a', 'b'])
    ap.add_argument('--material', choices=sorted(PROFILES), default='wood',
                    help='cutting data profile (default wood); also written into the file header')
    ap.add_argument('--out', help='output file name (default Mold_Half_<H>_complete.nc)')
    ap.add_argument('--reach', type=float, default=T2['reach'], help='T2 reach below the shank, mm (default 3.0)')
    ap.add_argument('--paper-pause', action='store_true',
                    help='stop with M600 after each tool change after T1 (spindle off) for a paper test')
    args = ap.parse_args()
    outdir, H = args.outdir, args.half.upper()
    T1.update(PROFILES[args.material]['T1'])
    T2.update(PROFILES[args.material]['T2'])
    T3.update(PROFILES[args.material]['T3'])
    T2['reach'] = args.reach
    lay = json.load(open(os.path.join(outdir, 'layout.json')))
    half = lay['halves'][H]
    BX, BY, T = lay['board_x'], lay['board_y'], lay['thickness']
    X0, X1, Y0, Y1 = lay['region']
    if H == 'B':                                  # half B is mirrored in X
        X0, X1 = BX - X1, BX - X0

    # ---------- target heightmap (Z relative to the board top; -50 = off the board) ----------
    mesh = trimesh.load(os.path.join(outdir, f'Mold_Half_{H}.stl'))
    gx = np.arange(X0, X1 + 1e-9, RES)
    gy = np.arange(Y0, Y1 + 1e-9, RES)
    GX, GY = np.meshgrid(gx, gy)
    org = np.c_[GX.ravel(), GY.ravel(), np.full(GX.size, T + 20.0)]
    loc, ri, _ = mesh.ray.intersects_location(org, np.tile([0, 0, -1.0], (GX.size, 1)), multiple_hits=False)
    h = np.full(GX.size, -50.0)
    h[ri] = loc[:, 2] - T
    h = h.reshape(GX.shape)
    h[GY > BY + 1e-6] = -50.0
    h[(GX < 0) | (GX > BX)] = -50.0
    for px, py in half['pins']:              # pin holes are cut by their own helix, not the rasters
        h[np.hypot(GX - px, GY - py) <= lay['pin_d'] / 2 + 0.1] = 0.0

    ix = lambda x: int(round((x - X0) / RES))
    iy = lambda y: int(round((y - Y0) / RES))
    sim = np.zeros_like(h)

    def stamp(x, y, z, prof):
        rp = prof.shape[0] // 2
        i, j = iy(y), ix(x)
        i0, j0 = max(i - rp, 0), max(j - rp, 0)
        i1, j1 = min(i + rp + 1, sim.shape[0]), min(j + rp + 1, sim.shape[1])
        if i0 >= i1 or j0 >= j1:
            return
        sub = prof[i0 - (i - rp):i1 - (i - rp), j0 - (j - rp):j1 - (j - rp)] + z
        np.minimum(sim[i0:i1, j0:j1], sub, out=sim[i0:i1, j0:j1])

    def profile_flat(R):
        rp = int(np.ceil(R / RES))
        yy, xx = np.ogrid[-rp:rp + 1, -rp:rp + 1]
        return np.where((xx * xx + yy * yy) * RES * RES <= R * R, 0.0, np.inf)

    def profile_ball(r):
        rp = int(np.ceil(r / RES))
        yy, xx = np.ogrid[-rp:rp + 1, -rp:rp + 1]
        d2 = (xx * xx + yy * yy) * RES * RES
        return np.where(d2 <= r * r, r - np.sqrt(np.clip(r * r - d2, 0, None)), np.inf)

    def sim_line(pts, prof):
        for a, b in zip(pts[:-1], pts[1:]):
            n = max(int(np.linalg.norm(b[:2] - a[:2]) / (RES / 2)), 1)
            for t in np.linspace(0, 1, n + 1):
                stamp(*(a + (b - a) * t), prof)

    def top(x, y):
        """Material height under the tool centre right now (simulated), -inf off the board."""
        if x < 0 or x > BX or y < 0 or y > BY:
            return -np.inf
        i, j = iy(y), ix(x)
        if 0 <= i < sim.shape[0] and 0 <= j < sim.shape[1]:
            return float(sim[i, j])
        return 0.0

    def profile_vbit(tip, half_angle, rmax=0.6):
        rp = int(np.ceil(rmax / RES))
        yy, xx = np.ogrid[-rp:rp + 1, -rp:rp + 1]
        d = np.sqrt((xx * xx + yy * yy).astype(float)) * RES
        return np.where(d <= rmax, np.maximum(d - tip, 0) / np.tan(np.radians(half_angle)), np.inf)

    pflat, pball = profile_flat(T1['R']), profile_ball(T2['r'])
    vents = [np.array(v, float) for v in half['vents']]
    detail = half.get('detail', [])
    ntools = 3 if detail else 2
    prog = Program([
        f'(Mold half {H} - complete job: {ntools} tools, {ntools - 1} tool changes. Material: {args.material.upper()})',
        '(TOOLS - library rack numbers:)',
        f'(  T1 = #{T1["lib"]} {T1["name"]} : roughing + alignment pin holes)',
        f'(  T2 = #{T2["lib"]} {T2["name"]} : finishing' + (' + vents)' if vents else ')'),
    ] + ([f'(  T3 = #{T3["lib"]} {T3["name"]} : logo detail. Paper-test Z before T3 as on the coin)'] if detail else []) + [
        f'(Entries ramp at {RAMP_DEG:g} deg max, pin holes helical. Auto Leveling off, probe Z0 on the top face.)',
        f'(WCS: X0 Y0 = front-left corner of board, Z0 = top of board. Pour edge = back, Y{BY:g})',
        f'(Board {BX:g} x {BY:g} x {T:g} mm, model scale {lay["scale"]:.3f})',
    ], pause=args.paper_pause)

    # ================= op 1, T1: roughing + pin holes =================
    prog.tool(T1, 'OPERATION 1 - T1 3.175mm FLAT: ROUGHING + PIN HOLES')
    t_start = prog.minutes
    drop1 = disk_dilate(h + T1['stock'], T1['R'] + T1['stock'])
    zmin = drop1[h > -40].min()
    levels = list(np.arange(-T1['stepdown'], zmin, -T1['stepdown'])) + [zmin]
    lines = np.arange(Y0 + 2, BY + 1e-9, T1['stepover'])
    prev = 0.0
    for L in levels:
        for k, y in enumerate(lines):
            row = drop1[iy(y)]
            segs = segments(row < prev - 0.02)
            for a, b in (segs if k % 2 == 0 else segs[::-1]):
                pts = np.c_[gx[a:b], np.full(b - a, y), np.maximum(L, row[a:b])]
                if k % 2:
                    pts = pts[::-1]
                pts = simplify(pts)
                prog.path(pts, T1['feed'], T1['plunge'], top)
                sim_line(pts, pflat)
        prev = L
    for px, py in half['pins']:
        prog.helix_hole(px, py, lay['pin_d'], lay['pin_depth'], T1['R'], T1['plunge'])
    t1 = prog.minutes - t_start

    # ================= op 2, T2: finishing (+ vents) =================
    prog.L += ['', '(===== TOOL CHANGE: remove T1 3.175mm flat, install T2 1.0mm ball =====)']
    prog.tool(T2, 'OPERATION 2 - T2 1.0mm BALL: FINISHING' + (' + VENTS' if vents else ''))
    t_start = prog.minutes
    # ball drop-cutter, limited so the 1/8" shank above the reach never touches a wall
    drop2 = np.maximum(ball_dilate(h, T2['r']), disk_dilate(h, T2['shankR']) - T2['reach'])
    cutmask = disk_dilate(((h < -0.02) & (h > -40)).astype(float), T2['r'] + 0.3) > 0.5   # not the off-board area
    for v in vents:              # keep the raster off the shallow vent channels; they are traced below
        for (xa, ya), (xb, yb) in zip(v[:-1], v[1:]):
            near = ((GX >= min(xa, xb) - 1.0) & (GX <= max(xa, xb) + 1.0) &
                    (GY >= min(ya, yb) - 1.0) & (GY <= max(ya, yb) + 1.0))
            cutmask &= ~(near & (h > -0.6))
    cutmask &= (GY <= BY + 1e-6) & (h > -40)
    so = T2['stepover']
    for k, y in enumerate(np.arange(Y0 + 1, BY + 1e-9, so)):          # pass 1: along X
        i = iy(y)
        for a, b in segments(cutmask[i]):
            pts = np.c_[gx[a:b], np.full(b - a, y), drop2[i, a:b]]
            if k % 2:
                pts = pts[::-1]
            pts = simplify(pts)
            prog.path(pts, T2['feed'], T2['plunge'], top)
            sim_line(pts, pball)
    for k, x in enumerate(np.arange(X0 + 1, X1 - 1, so)):            # pass 2: along Y
        j = ix(x)
        for a, b in segments(cutmask[:, j]):
            pts = np.c_[np.full(b - a, x), gy[a:b], drop2[a:b, j]]
            if k % 2:
                pts = pts[::-1]
            pts = simplify(pts)
            prog.path(pts, T2['feed'], T2['plunge'], top)
            sim_line(pts, pball)
    vz = -lay['vent_d']
    for v in vents:              # each vent starts off the board edge and runs into the cavity
        pts = np.c_[v, np.full(len(v), vz)]
        prog.path(pts, T2['vent_feed'], T2['plunge'], top)
        sim_line(np.clip(pts, [X0, Y0, -9], [X1 - RES, Y1 - RES, 9]), pball)
    t2 = prog.minutes - t_start

    # ================= op 3, T3: V-bit rest finishing of the logo areas =================
    t3 = 0.0
    if detail:
        prog.L += ['', '(===== TOOL CHANGE: remove T2 1.0mm ball, install T3 0.1mm 60deg V-bit =====)']
        prog.tool(T3, 'OPERATION 3 - T3 0.1mm V-BIT: LOGO DETAIL')
        t_start = prog.minutes
        pv = profile_vbit(T3['tip'], T3['half_angle'])
        for bx0, bx1, by0, by1 in detail:
            # work in a window around the logo (1 mm margin) so the V-bit drop-cutter stays quick
            wi0, wi1 = max(iy(by0) - 20, 0), min(iy(by1) + 21, sim.shape[0])
            wj0, wj1 = max(ix(bx0) - 20, 0), min(ix(bx1) + 21, sim.shape[1])
            win = (slice(wi0, wi1), slice(wj0, wj1))
            vd = lambda a: vbit_dilate(a[win], T3['tip'], T3['half_angle'])
            drop3 = vd(h)
            a0, a1 = max(ix(bx0), 0) - wj0, min(ix(bx1), len(gx) - 1) - wj0
            rows_y = np.arange(max(by0, Y0), min(by1, BY), T3['stepover'])
            ri = [iy(y) - wi0 for y in rows_y]
            # layers: never more than STEPDOWN below what the ball left, the last one on the final surface
            dsim = vd(sim)
            rest = (dsim - drop3)[ri, a0:a1 + 1]
            nlay = max(1, int(np.ceil(rest.max() / T3['stepdown'] - 1e-6)))
            print(f'T3 area {bx1 - bx0:.1f} x {by1 - by0:.1f} mm: ball left up to {rest.max():.2f} mm, {nlay} layer(s)')
            for lay_n in range(nlay):
                if lay_n:
                    dsim = vd(sim)
                for k, (y, i) in enumerate(zip(rows_y, ri)):
                    z = np.maximum(drop3[i, a0:a1 + 1], dsim[i, a0:a1 + 1] - T3['stepdown'])
                    work = z < dsim[i, a0:a1 + 1] - 0.005
                    work = maximum_filter1d(work.astype(np.uint8), 9) > 0        # small lead-in/out on the surface
                    for a, b in segments(work):
                        pts = np.c_[gx[wj0 + a0 + a:wj0 + a0 + b], np.full(b - a, y), z[a:b]]
                        if k % 2:
                            pts = pts[::-1]
                        pts = simplify(pts)
                        prog.path(pts, T3['feed'], T3['plunge'], top)
                        sim_line(pts, pv)
        t3 = prog.minutes - t_start

    nc = os.path.join(outdir, args.out or f'Mold_Half_{H}_complete.nc')
    prog.finish(nc)

    # ---------- verification against the target surface (+-1 cell tolerance at vertical walls) ----------
    inside = (GY <= BY) & (GX > X0 + 3) & (GX < X1 - 3) & (GY > Y0 + 3)
    gouge = (minimum_filter(h, 3) - sim)[inside]
    left = (sim - maximum_filter(h, 3))[inside & (h > -40)]
    print(f'{os.path.basename(nc)}: {len(prog.L)} lines | T1 {t1:.1f} min, T2 {t2:.1f} min'
          + (f', T3 {t3:.1f} min' if detail else '') + ' | '
          f'straight entries {prog.straight_entries} | max gouge {gouge.max():.3f} mm | material left 95% {np.percentile(left, 95):.3f}, max {left.max():.3f} mm')
    np.savez_compressed(os.path.join(outdir, f'sim_{H}.npz'), h=h, sim=sim, gx=gx, gy=gy,
                        t1=t1, t2=t2, t3=t3, gouge=gouge.max())


if __name__ == '__main__':
    main()
