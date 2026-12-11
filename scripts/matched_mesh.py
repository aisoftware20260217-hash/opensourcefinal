"""Export independent one-layer baselines in the inpainting camera convention."""
import json
from pathlib import Path
import numpy as np


def export_baselines(image, depth, intrinsics, directory, threshold=.04):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    height, width = depth.shape
    if image.shape != (height, width, 3) or not np.isfinite(depth).all() or depth.min() <= 0:
        raise ValueError('RGB and finite positive depth must share the same dimensions')
    pixel_intrinsics = np.diag([width, height, 1.]) @ intrinsics
    inverse = np.linalg.inv(pixel_intrinsics)
    rows, columns = np.mgrid[:height, :width]
    rays = np.stack([columns.ravel() + .5, rows.ravel() + .5, np.ones(width * height)], axis=1) @ inverse.T
    vertices = rays * depth.ravel()[:, None]
    disparity = (1 / depth).ravel()
    full_faces, cut_faces = [], []
    for row in range(height - 1):
        for col in range(width - 1):
            a = row * width + col; b, c, d = a + 1, a + width, a + width + 1
            for triangle in ((a, c, b), (b, c, d)):
                full_faces.append(triangle)
                values = disparity[list(triangle)]
                if float(values.max() - values.min()) <= threshold:
                    cut_faces.append(triangle)
    hfov = float(2 * np.arctan(1 / (2 * intrinsics[0, 0])))
    vfov = float(2 * np.arctan(1 / (2 * intrinsics[1, 1])))
    for filename, faces in (('single-layer.ply', full_faces), ('edge-cut.ply', cut_faces)):
        with (directory / filename).open('w', encoding='ascii') as stream:
            stream.write(f'ply\nformat ascii 1.0\ncomment H {height}\ncomment W {width}\ncomment hFov {hfov}\ncomment vFov {vfov}\n')
            stream.write(f'element vertex {len(vertices)}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nproperty uchar alpha\nelement face {len(faces)}\nproperty list uchar int vertex_index\nend_header\n')
            for point, color in zip(vertices, image.reshape(-1, 3)):
                stream.write(' '.join(f'{value:.9g}' for value in point) + ' ' + ' '.join(str(int(v)) for v in color) + ' 1\n')
            for triangle in faces:
                stream.write('3 ' + ' '.join(map(str, triangle)) + '\n')
    report = {
        'width': width, 'height': height, 'hFov': hfov, 'vFov': vfov,
        'intrinsics': intrinsics.tolist(), 'focus_depth': float(np.median(depth)),
        'single_layer_faces': len(full_faces), 'edge_cut_faces': len(cut_faces),
        'removed_faces': len(full_faces) - len(cut_faces), 'cut_disparity_threshold': threshold,
        'vertices': len(vertices),
        'conditions': 'Same DA depth, upstream PNG conversion, bilateral preprocessing, RGB resolution, intrinsics and camera. Independent baselines constructed BEFORE learned inpainting.',
        'baseline_is_inpainting_output_ablation': False,
        'baseline': 'single-layer.ply', 'edge_cut': 'edge-cut.ply', 'combined': 'result.ply',
    }
    np.save(directory / 'pre-inpainting-depth.npy', depth)
    (directory / 'comparison.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report
