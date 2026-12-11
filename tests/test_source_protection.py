import json
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from matched_mesh import export_baselines
from protect_source_surface import protect_surface
from diagnose_occlusion import read_ply

class SourceProtection(unittest.TestCase):
    def test_source_is_unchanged_and_foreground_synthesis_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            image = np.full((4,4,3), [50,100,150], np.uint8)
            k = np.array([[1,0,.5],[0,1,.5],[0,0,1.]])
            export_baselines(image, np.full((4,4), 2.), k, folder)
            source, _, header = read_ply(folder / 'single-layer.ply')
            # Two synthetic triangles occupy the same rays, one behind, one in front.
            vertices = np.concatenate([source, source[:3].copy(), source[:3].copy()])
            vertices[16:19,:3] *= 2; vertices[19:22,:3] *= .5
            vertices[16:,6] = 2
            # Simulate upstream modifying an observed depth. It must not propagate.
            vertices[0,:3] *= 3
            with (folder / 'result.ply').open('w') as stream:
                for line in header:
                    if line.startswith('element vertex '): line='element vertex 22\n'
                    elif line.startswith('element face '): line='element face 2\n'
                    stream.write(line)
                np.savetxt(stream, vertices, fmt='%.9g')
                stream.write('3 16 17 18\n3 19 20 21\n')
            report = protect_surface(folder)
            output, _, _ = read_ply(folder / 'protected.ply')
            np.testing.assert_array_equal(output[:16], source)
            self.assertEqual(report['retained_generated_faces'], 1)
            self.assertEqual(report['synth_vertices_in_front_of_source'], 3)

if __name__ == '__main__': unittest.main()
