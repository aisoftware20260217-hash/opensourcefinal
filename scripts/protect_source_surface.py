"""Preserve observed RGB/depth and use synthesis only behind the source surface.

This is a conservative mesh composition, not another learned model. The raw
upstream result remains available for diagnosis and comparison.
"""
import json
from pathlib import Path
import numpy as np
from diagnose_occlusion import read_ply


def protect_surface(folder):
    folder = Path(folder)
    generated, faces, header = read_ply(folder / 'result.ply')
    original, original_faces, _ = read_ply(folder / 'single-layer.ply')
    spec = json.loads((folder / 'comparison.json').read_text())
    w, h = spec['width'], spec['height']
    k = np.diag([w, h, 1]) @ np.array(spec['intrinsics'])
    depth = np.load(folder / 'pre-inpainting-depth.npy')
    u = np.floor(generated[:, 0] / generated[:, 2] * k[0, 0] + k[0, 2]).astype(int)
    v = np.floor(generated[:, 1] / generated[:, 2] * k[1, 1] + k[1, 2]).astype(int)
    inside = (u >= 0) & (u < w) & (v >= 0) & (v < h)
    reference = depth[np.clip(v, 0, h - 1), np.clip(u, 0, w - 1)]
    # Original vertices can be reassigned by upstream floating-island handling.
    # Rebuild their surface from the independent pre-inpainting export instead.
    synthetic = generated[:, 6] != 1
    behind = inside & synthetic & (generated[:, 2] >= reference * 1.001)
    kept = np.all(behind[faces], axis=1)
    synth_faces = faces[kept]
    used = np.unique(synth_faces)
    mapping = np.full(len(generated), -1, dtype=int)
    mapping[used] = np.arange(len(used)) + len(original)
    vertices = np.concatenate([original, generated[used]])
    combined_faces = np.concatenate([original_faces, mapping[synth_faces]])
    target = folder / 'protected.ply'
    with target.open('w', encoding='ascii') as stream:
        for line in header:
            if line.startswith('element vertex '):
                line = f'element vertex {len(vertices)}\n'
            elif line.startswith('element face '):
                line = f'element face {len(combined_faces)}\n'
            stream.write(line)
        np.savetxt(stream, vertices, fmt=['%.9g'] * 3 + ['%d'] * 4)
        np.savetxt(stream, np.column_stack([np.full(len(combined_faces), 3), combined_faces]), fmt='%d')
    stats = {'policy': 'independent continuous source surface + generated-only triangles behind source depth by 0.1%; viewer optionally cuts stretching using its actual camera envelope; no object-specific masks',
             'source_faces': len(original_faces), 'raw_faces': len(faces),
             'retained_generated_faces': len(synth_faces), 'protected_faces': len(combined_faces),
             'source_vertices_changed_by_upstream_over_2_percent': int(np.sum((~synthetic) & (abs(generated[:, 2] / reference - 1) > .02))),
             'synth_vertices_in_front_of_source': int(np.sum(synthetic & (generated[:, 2] < reference * .99))),
             'remaining_limitations': 'Source depth errors, residual stretching, disocclusion gaps and generated texture errors remain possible. Optional stretch removal can reveal gaps.'}
    (folder / 'source-protection.json').write_text(json.dumps(stats, indent=2) + '\n')
    return stats


if __name__ == '__main__':
    import sys
    for name in sys.argv[1:] or ['rocket', 'chelsea']:
        print(name, protect_surface(Path('outputs/quality-suite') / name / 'inpainting'))
