"""Input-contract checks for external relative disparity conversion."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("inpainting_cpu", ROOT / "scripts/inpainting_cpu.py")
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class DepthContract(unittest.TestCase):
    def test_rejects_nonfinite_and_constant(self):
        for values in (np.ones((8, 8)), np.array([[1, np.nan], [2, 3]])):
            with self.assertRaises(ValueError):
                adapter.normalized_disparity(values)

    def test_png_reader_preserves_near_far_direction(self):
        adapter.compatibility()
        sys.path.insert(0, str(ROOT / "vendor/3d-photo-inpainting"))
        from utils import read_MiDaS_depth
        disparity = np.tile(np.linspace(1, 9, 32, dtype=np.float32), (32, 1))
        normalized = adapter.normalized_disparity(disparity)
        with tempfile.TemporaryDirectory() as directory:
            png = Path(directory) / "depth.png"
            npy = Path(directory) / "depth.npy"
            cv2.imwrite(str(png), np.rint(normalized * 65535).astype(np.uint16))
            np.save(npy, disparity)
            png_depth = read_MiDaS_depth(str(png), 3., 32, 32)
            npy_depth = read_MiDaS_depth(str(npy), 3., 32, 32)
        self.assertGreater(png_depth[16, 1], png_depth[16, -2])
        np.testing.assert_allclose(png_depth, npy_depth, rtol=.001, atol=.001)


if __name__ == "__main__":
    unittest.main()
