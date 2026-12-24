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
#  * M6 T numbers run 1, 2, 3 ... in order: the Air's light strip draws segments only for T1 to T6 and blinks as a
#    whole for any other number. The rack number is in the comment on the M6 line (and belongs in the file name).
#  * M493.2 T-1 before every M6 clears the loaded tool. Otherwise M6 skips the change and the measuring when that
#    number is still loaded from an earlier job.
#  * vacuum: M851 S100 once the spindle is on, M852 before every tool change and at the end
#  * cautious, material-specific depth of cut and feeds; tools named by the rack number in the library
RAMP_DEG = 2.0
SAFE_START = 10.0

# Tools and cutting data per material. Library numbers are Don's tool-rack numbers.
#   #101  1/8in flat end, 2 flute, carbide, 3/8in flute
#   #206  Makera 1 mm ball nose, 2 flute, 1/8in shank, 4 mm flute (#202, 1 mm ball for metal, 3 mm flute, also fits)
#   #304  Makera 60 deg single-flute engraving bit, 0.1 mm tip (the coin's finishing bit; brass ran 100 mm/min)
PROFILES = {
    'wood': dict(
        T1=dict(n=101, lib='101', name='1/8in 3.175mm flat end 2FL carbide', R=3.175 / 2, rpm=10000, feed=800,
                plunge=300, stepdown=0.5, stepover=1.2, stock=0.15),
        T2=dict(n=206, lib='206', name='1mm ball nose 2FL, 4mm flute', r=0.5, reach=3.0, shankR=3.175 / 2,
                rpm=10000, feed=600, plunge=200, stepover=0.18, vent_feed=300),
        T3=dict(n=304, lib='304', name='60deg V-bit 0.1mm tip, 1FL engraving', tip=0.05, half_angle=30,
                rpm=10000, feed=300, plunge=100, stepover=0.08, stepdown=0.2)),
    'graphite': dict(   # first-try values, more cautious than wood until a graphite test cut says otherwise
        T1=dict(n=101, lib='101', name='1/8in 3.175mm flat end 2FL carbide', R=3.175 / 2, rpm=12000, feed=600,
                plunge=200, stepdown=0.3, stepover=1.0, stock=0.15),
        T2=dict(n=206, lib='206', name='1mm ball nose 2FL, 4mm flute', r=0.5, reach=3.0, shankR=3.175 / 2,
                rpm=12000, feed=500, plunge=150, stepover=0.15, vent_feed=250),
        T3=dict(n=304, lib='304', name='60deg V-bit 0.1mm tip, 1FL engraving', tip=0.05, half_angle=30,
                rpm=12000, feed=200, plunge=80, stepover=0.08, stepdown=0.15)),
}
# --conservative (graphite): no pass ever bites more than STEPDOWN below what is really there. Two cheap corn bits
# clear the spots the 1/8in flat could not enter, then the ball bits and the V-bit only take a thin skin.
# Feeds follow Don's own metal jobs (1/8in flat 180-210 mm/min, V-bit 100 with 40 plunge): slow, for bit life and finish.
SAFE_TOOLS = [
    dict(kind='flat', lib='407', name='2.0mm HOZLY corn, 10mm flute', use='clearing narrow spots', r=1.0, reach=9.5,
         rpm=12000, feed=250, plunge=120, stepover=0.5, stepdown=0.25, drop=0.5, stock=0.15, tol=0.3),
    dict(kind='flat', lib='406', name='1.0mm HOZLY corn, 7mm flute', use='clearing tight corners', r=0.5, reach=6.8,
         rpm=12000, feed=180, plunge=70, stepover=0.3, stepdown=0.12, drop=0.3, stock=0.12, tol=0.3),
    dict(kind='ball', lib='207', name='2mm ball nose 2FL, 12mm flute', use='smooth finishing', r=1.0, reach=10.0,
         rpm=12000, feed=280, plunge=150, stepover=0.25, stepdown=0.25, drop=0.6, stock=0.0, tol=0.04),
    dict(kind='ball', lib='202', name='1mm ball nose for metal 2FL, 3mm flute', use='fine detail', r=0.5, reach=2.8,
         rpm=12000, feed=210, plunge=90, stepover=0.15, stepdown=0.15, drop=0.35, stock=0.0, tol=0.03, vent_feed=120),
    dict(kind='vbit', lib='304', name=PROFILES['graphite']['T3']['name'], use='logo detail', tip=0.05, half_angle=30,
         rpm=12000, feed=100, plunge=40, stepover=0.1, stepdown=0.1, drop=0.2, stock=0.0, tol=0.01),
]
# --trim: a test of how much finishing a silver pour needs. No corn bits, #207 leaves visible tool lines on the smooth
# areas, and #202 only visits detail #207 cannot reach. Bites and feeds stay the same; the parting edge stays fine.
# (Coarser passes for #202 everywhere were tried in simulation: they lost the checkering and broke up the trigger guard.)
TRIM = {'207': dict(use='clearing + finishing', stepover=0.5, tol=0.12, rim_tol=0.04),
        '202': dict(stepover=0.25, tol=0.05, rest_only=True),
        '304': dict()}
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


def ball_erode(a, r):
    """Lowest height whose distance to the surface `a` is at most r."""
    rp = int(np.ceil(r / RES))
    out = np.full_like(a, 1e9)
    for dy in range(-rp, rp + 1):
        for dx in range(-rp, rp + 1):
            d2 = (dx * RES) ** 2 + (dy * RES) ** 2
            if d2 <= r * r:
                out = np.minimum(out, shift(a, dy, dx, 1e9) - np.sqrt(r * r - d2))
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
    return pts[index_simplify(pts, tol)]


def index_simplify(pts, tol=0.003):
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
    return keep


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
        self.swept = {}                 # tool number -> (radius, XY points visited below Z10)
        self.sweep = None

    def visit(self, a, b):
        if self.sweep is not None and min(a[2], b[2]) < SAFE_START - 1e-6:
            self.sweep += [tuple(a[:2]), tuple(b[:2])]

    def tool(self, t, banner):
        self.L += ['', f'(===== {banner} =====)', f'(RACK {t["n"]}: {t["name"]})']
        slot = 1 + sum(l.startswith('M6 ') for l in self.L)
        first = slot == 1
        if not first:
            self.rapid(z=SAFE)
            self.L.append('M5')
        self.L += ['M852', 'M493.2 T-1', f'M6 T{slot} (RACK {t["n"]} = {t["name"]})']          # vacuum off while the tool is changed and measured
        if not first and self.pause:   # optional pause after the tool is measured, spindle still off, for a paper test
            self.L += [f'(PAUSE FOR PAPER TEST of RACK {t["n"]}: spindle is OFF. Lay paper on an uncut spot,)',
                       '(jog to about Z1, step down 0.05 mm until the paper just drags. Work Z should read)',
                       '(about 0.1 mm. Do NOT re-zero. If off by more than 0.1 mm, stop the job and check the zero.)',
                       '(Raise to Z10 or higher and remove the paper BEFORE pressing Resume.)',
                       'M600']
        self.L += [f'M3 S{t["rpm"]}', 'M851 S100', 'G4 S3']      # vacuum on at 100% after the spindle
        self.sweep = None
        self.rapid(z=SAFE_START)
        self.sweep = self.swept.setdefault(t['n'], (3.175 / 2, []))[1]      # every bit has a 1/8in shank, and that is what meets a clamp

    def rapid(self, x=None, y=None, z=None):
        p = self.pos.copy()
        w = []
        for i, (k, v) in enumerate(zip('XYZ', (x, y, z))):
            if v is not None:
                p[i] = v
                w.append(f'{k}{num(v)}')
        self.minutes += np.linalg.norm(p - self.pos) / 3000
        self.visit(self.pos, p)
        self.pos = p
        self.L.append('G0 ' + ' '.join(w))

    def feed(self, x, y, z, f):
        p = np.array([x, y, z])
        self.minutes += np.linalg.norm(p - self.pos) / f
        self.visit(self.pos, p)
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

    def rest_path(self, pts, surf, t):
        """Cut pts, which lie at most t['stepdown'] below `surf` (tool height resting on the present material).
        Goes down through the open cavity to just above the material, sinks into it at RAMP_DEG or less
        (back and forth on short stretches), returns to clear the wedge, then cuts. Steep drops use the plunge feed."""
        slope = np.tan(np.radians(RAMP_DEG))
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]      # length along the surface
        bite = max((surf - pts[:, 2])[s <= t['stepdown'] / slope].max(), 0.0)

        def go(q):
            d = q - self.pos
            self.feed(*q, t['plunge'] if d[2] < -0.5 * np.hypot(d[0], d[1]) else t['feed'])

        z0 = pts[0, 2] + bite
        if self.pos[2] < CLEAR:
            self.rapid(z=CLEAR)
        self.rapid(pts[0, 0], pts[0, 1])                # still at Z10 right after a tool change
        if self.pos[2] > CLEAR:
            self.rapid(z=CLEAR)
        if z0 + 0.4 < CLEAR:
            self.feed(pts[0, 0], pts[0, 1], z0 + 0.4, 600)
        self.feed(pts[0, 0], pts[0, 1], z0, t['plunge'])
        if bite > 0.04:
            n = max(int(np.searchsorted(s, bite / slope)) + 1, 2)
            i, step, off = 0, 1, bite
            n = min(n, len(pts))
            while off > 0:
                if not 0 <= i + step < n:
                    step = -step
                off = max(off - slope * abs(s[i + step] - s[i]), 0.0)
                i += step
                go(pts[i] + [0, 0, off])
            for j in range(i - 1, -1, -1):                  # clear the wedge the ramp left
                go(pts[j])
        for q in pts[1:]:
            go(q)
        self.rapid(z=CLEAR)

    def helix_hole(self, px, py, d, depth, R, f):
        hr = (d - 2 * R) / 2
        if self.pos[2] < SAFE:
            self.rapid(z=SAFE)
        self.rapid(px + hr, py)                         # still at Z10 right after a tool change
        self.sweep += [(px - hr, py - hr), (px + hr, py + hr)]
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

    def edge_report(self, bx, by):
        """Header lines: the area each bit sweeps below Z10 (cuts and hops, 1/8in shank included) and where it
        comes within 1 mm of an edge of the block or passes it. Clamps must stay out of these areas."""
        out = ['(CLAMPS: keep them out of the areas below, 1/8in shank included. Bits hop between cuts at Z1 to Z3.)']
        self.reach = {}
        for n, (r, p) in self.swept.items():
            x, y = np.array(p).T
            box = (x.min() - r, x.max() + r, y.min() - r, y.max() + r)
            self.reach[n] = box
            out.append(f'(  RACK {n}: X{box[0]:.1f} to {box[1]:.1f}, Y{box[2]:.1f} to {box[3]:.1f})')
            for side, d in (('LEFT', -box[0]), ('RIGHT', box[1] - bx), ('FRONT', -box[2]), ('BACK', box[3] - by)):
                if d > 0.05:
                    out.append(f'(    PASSES the {side} edge by {d:.1f} mm)')
                elif d > -1:
                    out.append(f'(    comes within {max(-d, 0):.1f} mm of the {side} edge)')
        return out

    def finish(self, path, board=None):
        self.L += ['', '(===== END =====)']
        self.rapid(z=SAFE_START)                        # straight up and stop there: no XY move that could meet a clamp
        self.L += ['M5', 'M852', 'M30']
        if board:
            i = self.L.index('G21')
            self.L[i:i] = self.edge_report(*board)
        with open(path, 'w') as fh:
            fh.write('\n'.join(self.L) + '\n')


def vent_lines(half, bx, by):
    """Vent paths of a half. They start just off the block, so the 1 mm ball enters from the side without a plunge,
    but no further out than it needs (0.8 mm: its radius plus 0.3), because clamps may stand there."""
    over = 0.8
    return [np.clip(np.array(v, float), -over, [bx + over, by + over]) for v in half['vents']]


def conservative(args, H, lay, half, h, sim, gx, gy, GX, GY, prog, sim_line, profile_flat, profile_ball,
                 profile_vbit, t1):
    """Everything after T1 for --conservative. Each layer is measured from the simulated material, so no pass is
    deeper than the tool's stepdown, also where the 1/8in flat could not go."""
    BX, BY = lay['board_x'], lay['board_y']
    vents = vent_lines(half, BX, BY)
    detail = half.get('detail', [])
    tools = [dict(t, n=int(t['lib']), shankR=3.175 / 2) for t in SAFE_TOOLS if detail or t['kind'] != 'vbit']
    if args.trim:
        tools = [dict(t, **TRIM[t['lib']]) for t in tools if t['lib'] in TRIM]
    listed = tools if args.resume else [dict(T1, use='roughing + alignment pin holes')] + tools
    head = [f'(Mold half {H} - ' + ('FINISH ONLY: the 1/8in roughing and pin holes must already be cut' if args.resume
                                    else 'complete job') + '. Material: GRAPHITE. CONSERVATIVE'
            + (', TRIMMED FINISH)' if args.trim else ')'),
            '(TOOLS - T1, T2 ... in order for the light strip, RACK = library rack number:)'] + [
        f'(  T{i} = RACK {t["n"]} = {t["name"]} : {t["use"]}'
        + (' + vents' if vents and 'vent_feed' in t else '') + f', max bite {t["stepdown"]:g} mm)' for i, t in enumerate(listed, 1)] + [
        f'(Entries ramp at {RAMP_DEG:g} deg max. Auto Leveling off, Z0 on the top face.)',
        f'(WCS: X0 Y0 = front-left corner of board, Z0 = top of board. Pour edge = back, Y{BY:g})',
        f'(Board {BX:g} x {BY:g} x {lay["thickness"]:g} mm, model scale {lay["scale"]:.3f})']
    if args.resume:
        prog.L = head + ['G21', 'G90', 'G94', 'G17']
        prog.pos = np.array([0.0, 0.0, SAFE])
        prog.swept = {}                 # #101 does not run in this file
    else:
        prog.L = head + prog.L[prog.L.index('G21'):]

    base = (GY <= BY + 1e-6) & (h > -40)
    cavity = base & (disk_dilate(((h < -0.02) & (h > -40)).astype(float), 0.8) > 0.5)
    for v in vents:                                     # the shallow vents are traced by the 1 mm ball
        for (xa, ya), (xb, yb) in zip(v[:-1], v[1:]):
            near = ((GX >= min(xa, xb) - 1.0) & (GX <= max(xa, xb) + 1.0) &
                    (GY >= min(ya, yb) - 1.0) & (GY <= max(ya, yb) + 1.0))
            cavity &= ~(near & (h > -0.6))
    face = (base & (h > -0.02)).astype(float)
    rim = base & (h <= -0.02) & (disk_dilate(face, 0.5) > 0.5)      # 0.5 mm band inside the cavity outline
    logo = np.zeros_like(base)
    for bx0, bx1, by0, by1 in detail:
        logo |= (GX >= bx0) & (GX <= bx1) & (GY >= by0) & (GY <= by1)

    def layers(t, dilate, target, mask, prof):
        """Rest-machine down to `target` until nothing above tol is left. Corn bits step down in flat levels;
        ball and V-bits follow the surface, alternating X and Y passes."""
        step = int(round(t['stepover'] / RES))
        flat = t['kind'] == 'flat'
        level, quiet, n, zlow = 0.0, 0, 0, target[mask].min()
        tol = np.where(rim, t.get('rim_tol', t['tol']), t['tol'])     # finer along the parting edge
        while quiet < 2:
            n += 1
            if n > 200:
                raise SystemExit(f'#{t["lib"]}: not finished after 200 layers')
            surf = dilate(sim)
            # STEPDOWN is measured square to the surface, so a steep wall is skimmed instead of being cut in dozens
            # of tiny vertical steps; DROP caps how far down such a wall one pass may reach
            z = np.maximum(np.maximum(target, surf - t['drop']), ball_erode(surf, t['stepdown']))
            if flat:
                level = max(level - t['stepdown'], zlow)
                z = np.maximum(z, level)
            if 'reach' in t:                            # the shank must clear the material still standing
                z = np.maximum(z, disk_dilate(sim, t['shankR']) - t['reach'])
            todo = (mask & (target < surf - tol) & (z < surf - 0.01) &
                    # leftover measured square to the wall too, so the grid's error on a steep wall does not count
                    (target < (ball_erode(surf, t['tol']) if flat else (surf + minimum_filter(surf, 3)) / 2)))
            alongx = n % 2 == 1
            zz, ss, tt, mm = (z, surf, todo, mask) if alongx else (z.T, surf.T, todo.T, mask.T)
            u, w = (gx, gy) if alongx else (gy, gx)
            cut = 0
            for k, i in enumerate(range(step // 2, tt.shape[0], step)):
                if not tt[i].any():
                    continue
                row = (maximum_filter1d(tt[i].astype(np.uint8), 13) > 0) & mm[i]
                for a, b in segments(row):
                    if b - a < 3:
                        continue
                    c = np.full(b - a, w[i])
                    pts = np.c_[u[a:b], c, zz[i, a:b]] if alongx else np.c_[c, u[a:b], zz[i, a:b]]
                    sf = ss[i, a:b]
                    # keep the corner points of the path and of the material line above it
                    keep = np.unique(np.r_[index_simplify(pts), index_simplify(np.c_[pts[:, :2], sf])])
                    q = np.c_[pts, sf][keep]
                    if k % 2:
                        q = q[::-1]
                    prog.rest_path(q[:, :3], q[:, 3], t)
                    sim_line(q[:, :3], prof)
                    cut += 1
            quiet = 0 if cut or (flat and level > zlow) else quiet + 1
        return n - 2

    times, bigger = [], None
    for op, t in enumerate(tools, 1 if args.resume else 2):
        if op > 1:
            prog.L += ['', f'(===== TOOL CHANGE: install RACK {t["n"]} = {t["name"]} =====)']
        t0 = prog.minutes
        prog.tool(t, f'OPERATION {op} - RACK {t["n"]}: {t["use"].upper()}')
        if t['kind'] == 'flat':
            dil, prof = (lambda a, r=t['r']: disk_dilate(a, r)), profile_flat(t['r'])
            target = disk_dilate(h + t['stock'], t['r'] + t['stock'])
        elif t['kind'] == 'ball':
            dil, prof = (lambda a, r=t['r']: ball_dilate(a, r)), profile_ball(t['r'])
            target = dil(h)
        else:
            ys, xs = np.where(logo)
            win = (slice(max(ys.min() - 20, 0), ys.max() + 21), slice(max(xs.min() - 20, 0), xs.max() + 21))

            def dil(a, win=win):
                out = np.full_like(a, 9.0)
                out[win] = vbit_dilate(a[win], t['tip'], t['half_angle'])
                return out
            prof, target = profile_vbit(t['tip'], t['half_angle']), dil(h)
        mask = logo if t['kind'] == 'vbit' else cavity
        if t.get('rest_only') and bigger:           # only where the ball before it could not reach, not its tool lines
            reached = ball_erode(ball_dilate(h, bigger), bigger) + bigger
            missed = base & (reached - maximum_filter(h, 3) > 0.03)
            mask = cavity & (disk_dilate(missed.astype(float), 0.3) > 0.5)
        if t['kind'] == 'ball':
            bigger = t['r']
        n = layers(t, dil, target, mask, prof)
        if 'vent_feed' in t:
            depths = list(np.arange(-t['stepdown'], -lay['vent_d'] + 1e-6, -t['stepdown'])) + [-lay['vent_d']]
            for v in vents:                             # starts off the board edge, so there is no plunge
                for vz in depths:
                    pts = np.c_[v, np.full(len(v), vz)]
                    prog.path(pts, t['vent_feed'], t['plunge'])
                    sim_line(np.clip(pts, [gx[0], gy[0], -9], [gx[-1], gy[-1], 9]), prof)
        times.append(prog.minutes - t0)
        print(f'T{t["n"]}: {n} layers, {times[-1]:.1f} min, deepest target '
              f'{target[logo if t["kind"] == "vbit" else cavity].min():.2f}')

    nc = os.path.join(args.outdir, args.out or f'Mold_Half_{H}_conservative.nc')
    prog.finish(nc, (BX, BY))
    print(f'{os.path.basename(nc)}: {len(prog.L)} lines | total {sum(times) + (0 if args.resume else t1):.0f} min')
    np.savez_compressed(os.path.join(args.outdir, f'sim_{H}_conservative.npz'), h=h, sim=sim, gx=gx, gy=gy)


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
    ap.add_argument('--conservative', action='store_true',
                    help='graphite only: corn bits clear in thin layers, then 2 mm ball, 1 mm ball and V-bit')
    ap.add_argument('--resume', action='store_true',
                    help='with --conservative: leave the T1 work out of the file (that half is already roughed)')
    ap.add_argument('--trim', action='store_true',
                    help='with --conservative: 4 bits instead of 6 and coarser smooth areas, about a third less time')
    args = ap.parse_args()
    if args.trim and not args.conservative:
        ap.error('--trim needs --conservative')
    if args.conservative and (args.material != 'graphite' or args.paper_pause):
        ap.error('--conservative needs --material graphite and has no --paper-pause')
    if args.resume and not args.conservative:
        ap.error('--resume needs --conservative')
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
    vents = vent_lines(half, BX, BY)
    detail = half.get('detail', [])
    ntools = 3 if detail else 2
    prog = Program([
        f'(Mold half {H} - complete job: {ntools} tools, {ntools - 1} tool changes. Material: {args.material.upper()})',
        '(TOOLS - T1, T2 ... in order for the light strip, RACK = library rack number:)',
        f'(  T1 = RACK {T1["n"]} = {T1["name"]} : roughing + alignment pin holes)',
        f'(  T2 = RACK {T2["n"]} = {T2["name"]} : finishing' + (' + vents)' if vents else ')'),
    ] + ([f'(  T3 = RACK {T3["n"]} = {T3["name"]} : logo detail)'] if detail else []) + [
        f'(Entries ramp at {RAMP_DEG:g} deg max, pin holes helical. Auto Leveling off, probe Z0 on the top face.)',
        f'(WCS: X0 Y0 = front-left corner of board, Z0 = top of board. Pour edge = back, Y{BY:g})',
        f'(Board {BX:g} x {BY:g} x {T:g} mm, model scale {lay["scale"]:.3f})',
    ], pause=args.paper_pause)

    # ================= op 1, T1: roughing + pin holes =================
    prog.tool(T1, 'OPERATION 1 - RACK 101 3.175mm FLAT: ROUGHING + PIN HOLES')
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

    if args.conservative:
        conservative(args, H, lay, half, h, sim, gx, gy, GX, GY, prog, sim_line, profile_flat, profile_ball,
                     profile_vbit, t1)
        return

    # ================= op 2, T2: finishing (+ vents) =================
    prog.L += ['', '(===== TOOL CHANGE: remove RACK 101 3.175mm flat, install RACK 206 1.0mm ball =====)']
    prog.tool(T2, 'OPERATION 2 - RACK 206 1.0mm BALL: FINISHING' + (' + VENTS' if vents else ''))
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
        prog.L += ['', '(===== TOOL CHANGE: remove RACK 206 1.0mm ball, install RACK 304 0.1mm 60deg V-bit =====)']
        prog.tool(T3, 'OPERATION 3 - RACK 304 0.1mm V-BIT: LOGO DETAIL')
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
    prog.finish(nc, (BX, BY))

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
