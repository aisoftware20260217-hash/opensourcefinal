"""Build a static background plate from the farthest samples in an Inpainting mesh."""
import json
from pathlib import Path
import cv2
import numpy as np
from scipy.ndimage import distance_transform_edt

def build_plate(folder, w, h, intrinsics):
    with (folder / "result.ply").open() as stream:
        for line in stream:
            if line.startswith("element vertex "):
                count = int(line.split()[-1])
            if line.strip() == "end_header":
                break
        vertices = np.loadtxt(stream, max_rows=count)
    x, y, z = vertices[:, :3].T
    k = np.diag([w, h, 1]) @ np.array(intrinsics)
    u = np.floor(x / z * k[0,0] + k[0,2]).astype(int)
    v = np.floor(y / z * k[1,1] + k[1,2]).astype(int)
    valid = (u>=0)&(u<w)&(v>=0)&(v<h)&(z>0)
    order = np.where(valid)[0]
    order = order[np.argsort(z[order])]
    depth = np.zeros((h,w))
    color = np.zeros((h,w,3), np.uint8)
    depth[v[order],u[order]] = z[order]
    color[v[order],u[order]] = vertices[order,3:6]
    # Retain distant samples, then extend their colors under foreground silhouettes.
    known = depth >= np.quantile(depth[depth>0], .70)
    nearest = distance_transform_edt(~known, return_distances=False, return_indices=True)
    plate = cv2.GaussianBlur(color[tuple(nearest)], (5,5), 1)
    if not cv2.imwrite(str(folder / "repair-plate.png"), plate[:,:,::-1]):
        raise OSError("Could not save repair plate")


if __name__ == "__main__":
    folder = Path("outputs/width-comparison/w70")
    spec = json.loads((folder / "comparison.json").read_text())
    build_plate(folder, spec["width"], spec["height"], spec["intrinsics"])
