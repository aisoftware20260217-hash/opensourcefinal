"""Generate image.png, depth.npy, 8/16-bit depth PNGs and timing metadata."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from photo3d.pipeline import run_depth

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, default=Path("outputs/demo"))
    parser.add_argument("--input-size", type=int, choices=[280, 392, 518], default=392)
    args = parser.parse_args()
    print(json.dumps(run_depth(args.image.read_bytes(), args.output, args.input_size), ensure_ascii=False, indent=2))
