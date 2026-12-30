"""Write a small anvil-shaped test part (STL) for trying the pipeline without your own model.

Usage:  python sample_part.py OUT.stl

Roughly the proportions of the anvil the mold was first made for: 53 x 18 x 15.7 mm,
two feet on the base (Z=0), a waist, a face plate with a horn on the left and a heel on the right.
"""
import sys
import numpy as np
import trimesh
from manifold3d import Manifold


def box(x0, x1, y0, y1, z0, z1):
    return Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def main():
    feet = box(-14, 11, -9, 9, 0, 5.5) - box(-4.5, 3, -10, 10, -1, 3.0)       # two feet with an arch between
    waist = box(-10, 7, -7, 7, 5.5, 10.5)
    face = box(-16, 20, -8, 8, 10.5, 15.7)
    horn = Manifold.batch_hull([box(-16.5, -15.5, -6, 6, 11, 15.7),
                                Manifold.sphere(0.6, 24).translate([-27, 0, 14.9])])
    heel = Manifold.batch_hull([box(19, 20, -6, 6, 12, 15.7), box(26.5, 27, -4, 4, 14.3, 15.7)])
    part = feet + waist + face + horn + heel
    m = part.to_mesh()
    tm = trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)
    tm.export(sys.argv[1])
    print(f'{sys.argv[1]}: extents {np.round(tm.extents, 2).tolist()} mm, watertight {tm.is_watertight}')


if __name__ == '__main__':
    main()
