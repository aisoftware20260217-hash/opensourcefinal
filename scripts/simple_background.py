"""Bounded CPU fallback: preserve source mesh and fill one flat background.

This does not run the learned 3D Photo Inpainting networks.
"""
import json
from pathlib import Path
import time
import cv2
import numpy as np

def build_simple_background(image_path, depth_path, destination):
    from matched_mesh import export_baselines
    destination = Path(destination); destination.mkdir(parents=True, exist_ok=True)
    began = time.monotonic()
    image = cv2.imread(str(image_path))
    disparity = np.load(depth_path)
    h, w = image.shape[:2]
    factor = min(1, 224 / max(h, w)); w, h = round(w * factor), round(h * factor)
    image = cv2.resize(image, (w, h), interpolation=cv2.INTER_AREA)
    disparity = cv2.resize(disparity, (w, h), interpolation=cv2.INTER_LINEAR)
    span = np.ptp(disparity)
    normalized = (disparity - disparity.min()) / max(float(span), 1e-8)
    depth = 1 / (normalized * 3 + .05)
    k = np.array([[max(h,w)/w, 0, .5], [0, max(h,w)/h, .5], [0,0,1]], dtype=np.float32)
    export_baselines(image[:,:,::-1], depth, k, destination)
    # Leave known distant pixels intact, fill only the region behind near ones.
    mask = np.uint8(depth < np.quantile(depth, .7)) * 255
    mask = cv2.dilate(mask, np.ones((3,3), np.uint8))
    if np.all(mask): mask[:] = 0
    plate = cv2.inpaint(image, mask, 3, cv2.INPAINT_TELEA)
    if not cv2.imwrite(str(destination / 'repair-plate.png'), plate):
        raise OSError('Could not write fallback background')
    import shutil
    shutil.copy2(destination / 'single-layer.ply', destination / 'protected.ply')
    report = {'status':'passed', 'method':'simple_background', 'learned_inpainting':False,
              'image_size':[w,h], 'total_seconds':round(time.monotonic()-began,3),
              'limitation':'One flat background filled with OpenCV. Hidden geometry and texture are approximate.'}
    (destination / 'fallback.json').write_text(json.dumps(report, indent=2))
    return report

if __name__ == '__main__':
    import sys
    print(build_simple_background(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])))
