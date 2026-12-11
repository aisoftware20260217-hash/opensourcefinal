"""Compare generated vertex depths with the source depth at the same pixel."""
import json
from pathlib import Path
import numpy as np

def read_ply(path):
    with Path(path).open() as stream:
        header = []
        for line in stream:
            header.append(line)
            if line.strip() == 'end_header':
                break
        count = int(next(x for x in header if x.startswith('element vertex ')).split()[-1])
        vertices = np.loadtxt(stream, max_rows=count)
        faces = np.loadtxt(stream, dtype=int)[:, 1:]
    return vertices, faces, header
