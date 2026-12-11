import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from photo3d.pipeline import normalize_depth, read_image


class DepthContractTests(unittest.TestCase):
    def test_depth_direction_and_constant_map(self):
        result = normalize_depth(np.array([[2, 4], [6, 10]], dtype=np.float32))
        self.assertEqual(result[0, 0], 0)
        self.assertEqual(result[1, 1], 1)
        self.assertTrue(np.array_equal(normalize_depth(np.ones((2, 3))), np.zeros((2, 3))))

    def test_rejects_invalid_depth(self):
        for values in (np.array([1, 2]), np.array([[1, float('nan')]])):
            with self.assertRaises(ValueError):
                normalize_depth(values)

    def test_image_orientation_and_dimension_limit(self):
        source = Image.new('RGB', (200, 100), (255, 0, 0))
        exif = source.getexif(); exif[274] = 6
        data = io.BytesIO(); source.save(data, format='JPEG', exif=exif)
        result = read_image(data.getvalue(), max_side=80)
        self.assertEqual(result.shape, (80, 40, 3))
        self.assertGreater(int(result[0, 0, 2]), 240)  # OpenCV BGR, red remains red.


if __name__ == '__main__':
    unittest.main()
