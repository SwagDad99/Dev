"""Render a toolpath preview for both halves.

Usage:  python preview.py OUTDIR [OUT.png]      (default OUTDIR/toolpath_preview.png)

One row per half: the toolpaths from the NC file (#101 roughing/pins in orange, #206 finishing/vents
in blue, rapids hidden), the simulated cut depth, and the material the cut leaves behind
(narrow slots the 1 mm ball cannot reach show up bright).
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
from scipy.ndimage import maximum_filter

WORD = re.compile(r'([XYZIJ])(-?[\d.]+)')


def toolpaths(path):
    """Return {tool number: list of XY segments} for feed moves."""
    segs, tool, pos = {}, 0, np.zeros(3)
    for raw in open(path):
        line = re.sub(r'\(.*?\)', '', raw).strip()
        if not line:
            continue
        if re.match(r'M0?6\b', line):
            tool = int(re.search(r'T(\d+)', line).group(1))
            continue
        g = line.split()[0]
        if g not in ('G0', 'G1', 'G2', 'G3'):
            continue
        w = dict((k, float(v)) for k, v in WORD.findall(line))
        new = pos.copy()
        for i, k in enumerate('XYZ'):
            if k in w:
                new[i] = w[k]
        if g == 'G1':
            segs.setdefault(tool, []).append([pos[:2].copy(), new[:2].copy()])
        elif g in ('G2', 'G3'):             # draw the full circle of the helix
            c = pos[:2] + [w.get('I', 0), w.get('J', 0)]
            r = np.hypot(w.get('I', 0), w.get('J', 0))
            t = np.linspace(0, 2 * np.pi, 33)
            p = np.c_[c[0] + r * np.cos(t), c[1] + r * np.sin(t)]
            segs.setdefault(tool, []).extend([[a, b] for a, b in zip(p[:-1], p[1:])])
        pos = new
    return segs


def main():
    outdir = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(outdir, 'toolpath_preview.png')
    lay = json.load(open(os.path.join(outdir, 'layout.json')))
    bx, by = lay['board_x'], lay['board_y']
    halves = [h for h in 'AB' if os.path.exists(os.path.join(outdir, f'sim_{h}.npz'))]
    fig, ax = plt.subplots(len(halves), 3, figsize=(17, 5.6 * len(halves)), squeeze=False)
    colors = {101: '#e8710a', 206: '#1a73e8'}
    for r, H in enumerate(halves):
        d = np.load(os.path.join(outdir, f'sim_{H}.npz'))
        h, s, gx, gy = d['h'], d['sim'], d['gx'], d['gy']
        ext = [gx[0], gx[-1], gy[0], gy[-1]]
        a = ax[r, 0]
        for tool, sg in sorted(toolpaths(os.path.join(outdir, f'Mold_Half_{H}_complete.nc')).items(), reverse=True):
            a.add_collection(LineCollection(sg, colors=colors.get(tool, 'k'), linewidths=0.35 if tool == 101 else 0.2,
                                            label=f'T{tool}', alpha=0.8))
        a.plot([0, bx, bx, 0, 0], [0, 0, by, by, 0], 'k-', lw=1)
        a.set_xlim(-4, bx + 4); a.set_ylim(-4, by + 4); a.set_aspect('equal')
        a.legend(loc='lower center', ncol=2, fontsize=8)
        a.set_title(f'Half {H}: toolpaths (#101 orange, #206 blue)  #101 {float(d["t1"]):.0f} + #206 {float(d["t2"]):.0f} min')
        a.annotate('POUR EDGE', (bx / 2, by + 1), ha='center', va='bottom', fontsize=8)
        im = ax[r, 1].imshow(np.where(h < -40, np.nan, -s), origin='lower', extent=ext, cmap='viridis_r', vmin=0)
        ax[r, 1].set_title(f'Half {H}: simulated cut depth (mm)')
        fig.colorbar(im, ax=ax[r, 1], shrink=0.8)
        left = s - maximum_filter(h, 3)
        left[h < -40] = 0
        im = ax[r, 2].imshow(np.clip(left, 0, 1), origin='lower', extent=ext, cmap='magma', vmin=0, vmax=1)
        ax[r, 2].set_title(f'Half {H}: material left (mm, clipped at 1)')
        fig.colorbar(im, ax=ax[r, 2], shrink=0.8)
        for a in ax[r]:
            a.set_xlabel('X mm'); a.set_ylabel('Y mm')
    plt.savefig(out, dpi=90, bbox_inches='tight')
    print('wrote', out)


if __name__ == '__main__':
    main()
