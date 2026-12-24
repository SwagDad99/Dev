"""Sample a part model into a two-sided heightfield for a split mold.

Usage:  python heights.py MODEL.stl|MODEL.3mf OUT.npz [--res 0.077]

The part is split on the model's XZ plane through the centre of its Y extent:
  * model X  -> across the mold (left/right)
  * model Z  -> along the mold, Z=0 (the part's base) faces the pour edge
  * model Y  -> into the halves (ymin side goes in half A, ymax side in half B)

For every (x, z) grid point we cast rays along +Y and -Y and keep the outermost
surface on each side. That makes the cavity "pull" straight out of each half:
any undercut along Y is filled in automatically. Works on meshes that are not
watertight or are made of many shells (common for 3MF exports).
"""
import argparse
import numpy as np
import trimesh


def load_mesh(path):
    m = trimesh.load(path)
    if isinstance(m, trimesh.Scene):
        m = m.to_geometry()
    return m


def intersector(mesh):
    try:  # Embree is ~50x faster; fall back to the pure-python engine
        from trimesh.ray.ray_pyembree import RayMeshIntersector
        return RayMeshIntersector(mesh)
    except Exception:
        from trimesh.ray.ray_triangle import RayMeshIntersector
        return RayMeshIntersector(mesh)


def heightfield(mesh, res):
    (x0, y0, z0), (x1, y1, z1) = mesh.bounds
    yc = (y0 + y1) / 2
    xs = np.arange(x0 - 2 * res, x1 + 2 * res, res)
    zs = np.arange(z0 - 2 * res, z1 + 2 * res, res)
    X, Z = np.meshgrid(xs, zs)          # rows = z, cols = x
    n = X.size
    ray = intersector(mesh)
    out = {}
    for name, start, d in [('ymax', y1 + 5, -1.0), ('ymin', y0 - 5, 1.0)]:
        org = np.c_[X.ravel(), np.full(n, start), Z.ravel()]
        dirs = np.tile([0.0, d, 0.0], (n, 1))
        locs, ri, _ = ray.intersects_location(org, dirs, multiple_hits=True)
        if d < 0:
            v = np.full(n, -np.inf)
            np.maximum.at(v, ri, locs[:, 1])
        else:
            v = np.full(n, np.inf)
            np.minimum.at(v, ri, locs[:, 1])
        v[np.isinf(v)] = np.nan
        out[name] = v.reshape(X.shape)
    return dict(xs=xs, zs=zs, yc=yc, **out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('model')
    ap.add_argument('out')
    ap.add_argument('--rotate-y', type=float, default=0.0,
                    help='turn the model about its Y axis first, degrees (e.g. to level a part a slicer tilted)')
    ap.add_argument('--res', type=float, default=0.077, help='grid step at full model scale, mm (default 0.077)')
    a = ap.parse_args()
    mesh = load_mesh(a.model)
    if a.rotate_y:
        mesh.apply_transform(trimesh.transformations.rotation_matrix(np.radians(a.rotate_y), [0, 1, 0]))
    print(f'model extents (mm): {np.round(mesh.extents, 2).tolist()}  faces: {len(mesh.faces)}')
    hf = heightfield(mesh, a.res)
    np.savez(a.out, **hf)
    hit = np.isfinite(hf['ymax'])
    print(f"grid {hit.shape}  hit fraction {hit.mean():.3f}  "
          f"max half depth A/B {np.nanmax(hf['yc'] - hf['ymin']):.2f} / {np.nanmax(hf['ymax'] - hf['yc']):.2f} mm")


if __name__ == '__main__':
    main()
