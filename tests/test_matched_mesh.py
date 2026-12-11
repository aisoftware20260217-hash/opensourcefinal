import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('matched_mesh', ROOT / 'scripts/matched_mesh.py')
matched = importlib.util.module_from_spec(spec)
spec.loader.exec_module(matched)


class MatchedBaselineTests(unittest.TestCase):
    def test_camera_projection_and_edge_cut_preserve_input(self):
        depth = np.ones((3, 4), dtype=np.float32); depth[:, 2:] = 3
        image = np.full((3, 4, 3), 127, dtype=np.uint8)
        intrinsics = np.array([[1, 0, .5], [0, 4 / 3, .5], [0, 0, 1]], dtype=np.float32)
        original = depth.copy()
        with tempfile.TemporaryDirectory() as directory:
            report = matched.export_baselines(image, depth, intrinsics, directory)
            self.assertEqual(report['single_layer_faces'], 12)
            self.assertGreater(report['removed_faces'], 0)
            self.assertFalse(report['baseline_is_inpainting_output_ablation'])
            bodies = []
            for file in ('single-layer.ply', 'edge-cut.ply'):
                text = (Path(directory) / file).read_text()
                bodies.append(text.split('end_header\n')[1].splitlines()[:12])
            self.assertEqual(bodies[0], bodies[1])
            xyz = np.array([list(map(float, line.split()[:3])) for line in bodies[0]])
            pix = xyz @ (np.diag([4, 3, 1]) @ intrinsics).T
            pix = pix[:, :2] / pix[:, 2:]
            y, x = np.mgrid[:3, :4]
            np.testing.assert_allclose(pix, np.stack([x.ravel() + .5, y.ravel() + .5], axis=1), atol=1e-6)
        np.testing.assert_array_equal(depth, original)

    def test_rejects_invalid_shared_input(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                matched.export_baselines(np.zeros((3, 4, 3)), np.zeros((3, 4)), np.eye(3), directory)


if __name__ == '__main__':
    unittest.main()
