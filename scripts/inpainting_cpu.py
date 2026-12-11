"""Run official 3D Photo Inpainting's mesh stage on CPU with external disparity.

Compatibility is confined to this process; upstream source is not modified.
No MiDaS download or offscreen OpenGL/video renderer is needed.
"""
import argparse
from datetime import datetime, timezone
import importlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import time
import traceback
import types

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "vendor/3d-photo-inpainting"


def normalized_disparity(array):
    import numpy as np
    values = np.asarray(array, dtype=np.float32)
    if values.ndim != 2 or not np.isfinite(values).all():
        raise ValueError("Disparity must be a finite H x W array")
    span = float(values.max() - values.min())
    if span < 1e-8:
        raise ValueError("Constant disparity cannot be normalized by upstream reader")
    return (values - values.min()) / span


def mesh_summary(path):
    """Validate ASCII PLY geometry and count upstream layer markers."""
    import math
    from collections import Counter
    vertex_count = face_count = None
    layers = Counter()
    minimum, maximum = [float("inf")] * 3, [float("-inf")] * 3
    with path.open() as stream:
        for line in stream:
            if line.startswith("element vertex "):
                vertex_count = int(line.split()[-1])
            elif line.startswith("element face "):
                face_count = int(line.split()[-1])
            elif line.strip() == "end_header":
                break
        if not vertex_count or not face_count:
            raise ValueError("Empty PLY geometry")
        for _ in range(vertex_count):
            values = stream.readline().split()
            xyz = [float(value) for value in values[:3]]
            if len(values) != 7 or not all(math.isfinite(value) for value in xyz):
                raise ValueError("Malformed/nonfinite PLY vertex")
            for axis in range(3):
                minimum[axis] = min(minimum[axis], xyz[axis])
                maximum[axis] = max(maximum[axis], xyz[axis])
            layers[int(values[6])] += 1
        for _ in range(face_count):
            values = [int(value) for value in stream.readline().split()]
            if len(values) != 4 or values[0] != 3 or any(index < 0 or index >= vertex_count for index in values[1:]):
                raise ValueError("Invalid PLY triangle indices")
    return {"vertices": vertex_count, "triangles": face_count,
            "finite_coordinates_and_valid_indices": True,
            "bounds_min": minimum, "bounds_max": maximum,
            "upstream_layer_marker_counts": dict(sorted(layers.items())),
            "alpha_is_opacity": False}


def compatibility():
    import numpy as np
    import networkx as nx
    # Upstream uses removed NumPy scalar aliases and Graph.node once.
    if "int" not in np.__dict__:
        np.int = int
    if "float" not in np.__dict__:
        np.float = float
    if "bool" not in np.__dict__:
        np.bool = np.bool_
    if not hasattr(nx.Graph, "node"):
        nx.Graph.node = property(lambda graph: graph._node)
    # Upstream imports scipy.misc but does not call it in the mesh path.
    try:
        importlib.import_module("scipy.misc")
    except ModuleNotFoundError:
        sys.modules["scipy.misc"] = types.ModuleType("scipy.misc")


def run(args, report):
    import cv2
    import numpy as np
    import torch
    import yaml

    compatibility()
    sys.path.insert(0, str(UPSTREAM))
    from utils import read_MiDaS_depth
    from bilateral_filtering import sparse_bilateral_filtering
    from networks import Inpaint_Color_Net, Inpaint_Depth_Net, Inpaint_Edge_Net
    from mesh import write_ply

    torch.set_num_threads(args.threads)
    torch.manual_seed(0)
    np.random.seed(0)
    args.outdir.mkdir(parents=True, exist_ok=True)
    image_bgr = cv2.imread(str(args.image))
    if image_bgr is None:
        raise ValueError(f"Unreadable image: {args.image}")
    image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    disparity = np.load(args.depth) if args.depth.suffix == ".npy" else cv2.imread(str(args.depth), cv2.IMREAD_UNCHANGED)
    if disparity is None or disparity.ndim != 2:
        raise ValueError("Unreadable/non-grayscale disparity")
    if disparity.shape != image.shape[:2]:
        # The official moon example ships a 640px map with a 2100px photo.
        # Accept same-aspect maps; fail rather than distort different crops.
        if abs(disparity.shape[0] / disparity.shape[1] - image.shape[0] / image.shape[1]) > .005:
            raise ValueError("Image/disparity aspect ratios differ")
        report["source_image_resampled_to_depth"] = list(disparity.shape[::-1])
        image = cv2.resize(image, disparity.shape[::-1], interpolation=cv2.INTER_AREA)
    disp = normalized_disparity(disparity)
    png_path = args.outdir / "input-disparity-16bit.png"
    if not cv2.imwrite(str(png_path), np.rint(disp * 65535).astype(np.uint16)):
        raise OSError("Could not write disparity PNG")
    height, width = image.shape[:2]
    factor = args.size / max(height, width)
    out_h, out_w = max(16, round(height * factor)), max(16, round(width * factor))
    resized_image = cv2.resize(image, (out_w, out_h), interpolation=cv2.INTER_AREA)
    depth = read_MiDaS_depth(str(png_path), 3.0, out_h, out_w)
    if not np.isfinite(depth).all() or depth.min() <= 0:
        raise ValueError("Upstream metric-like depth conversion invalid")
    config = yaml.safe_load((UPSTREAM / "argument.yml").read_text())
    config.update(gpu_ids=-1, require_midas=False, use_boostmonodepth=False,
                  depth_format=".png", save_ply=True, load_ply=False,
                  inference_video=False, offscreen_rendering=False,
                  output_h=out_h, output_w=out_w, original_h=out_h, original_w=out_w,
                  gray_image=False, longer_side_len=args.size,
                  extrapolate_border=args.extrapolate_border,
                  # Even without border synthesis, edge tracing needs padded
                  # neighbors beyond the image (upstream assumes this margin).
                  extrapolation_thickness=16,
                  background_thickness=args.background_width, context_thickness=args.context_width,
                  background_thickness_2=args.background_width, context_thickness_2=args.context_width_2,
                  largest_size=256, sparse_iter=3, filter_size=[5, 5, 3])
    (args.outdir / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    report['synthesis_region'] = {key: config[key] for key in ('background_thickness', 'background_thickness_2', 'context_thickness', 'context_thickness_2', 'largest_size')}
    _, filtered = sparse_bilateral_filtering(depth.copy(), resized_image.copy(), config,
                                             num_iter=config["sparse_iter"], spdb=False)
    depth = filtered[-1]
    # Expand at the shared 320px (or selected size) grid AFTER common bilateral
    # preprocessing. Min positive depth equals max inverse-depth dilation.
    # Both expansion-only and expansion+inpainting consume this exact array.
    radius = args.foreground_expansion
    report['foreground_expansion'] = {'radius_grid_pixels': radius, 'stage': 'after common bilateral filtering; before independent baseline and learned inpainting'}
    if radius:
        depth = cv2.erode(depth, np.ones((2 * radius + 1, 2 * radius + 1), np.uint8), borderType=cv2.BORDER_REPLICATE)
    models = []
    for model_type, filename in ((Inpaint_Edge_Net, "edge-model.pth"),
                                 (Inpaint_Depth_Net, "depth-model.pth"),
                                 (Inpaint_Color_Net, "color-model.pth")):
        model = model_type()
        weights = torch.load(UPSTREAM / "checkpoints" / filename,
                             map_location="cpu", weights_only=True)
        model.load_state_dict(weights, strict=True)
        model.eval()  # Upstream PartialConv network overrides train() without returning self.
        model.to("cpu")
        models.append(model)
    intrinsics = np.array([[max(height, width) / width, 0, (width // 2) / width],
                           [0, max(height, width) / height, (height // 2) / height],
                           [0, 0, 1]], dtype=np.float32)
    if args.export_comparison:
        from matched_mesh import export_baselines
        report['comparison'] = export_baselines(resized_image, depth.copy(), intrinsics, args.outdir, config['depth_threshold'])
        cv2.imwrite(str(args.outdir / 'pre-inpainting-image.png'), cv2.cvtColor(resized_image, cv2.COLOR_RGB2BGR))
    output = args.outdir / "result.ply"
    began = time.perf_counter()
    with torch.inference_mode():
        result = write_ply(resized_image, depth, intrinsics, str(output), config,
                           models[2], models[0], models[0], models[1])
    if result is False or not output.exists():
        raise RuntimeError("Upstream mesh generation returned False or omitted the PLY")
    if args.repair_plate:
        from build_repair_plate import build_plate
        build_plate(args.outdir, out_w, out_h, intrinsics)
    if args.export_comparison:
        from protect_source_surface import protect_surface
        report['source_protection'] = protect_surface(args.outdir)
    with output.open() as stream:
        header = stream.read(1200)
    report.update(status="passed", device="cpu", mesh=str(output),
                  mesh_bytes=output.stat().st_size, mesh_header=header.split("end_header")[0],
                  mesh_seconds=round(time.perf_counter() - began, 3),
                  geometry=mesh_summary(output),
                  image_size=[out_w, out_h], torch_version=torch.__version__,
                  depth_direction="larger disparity = nearer; upstream converts inverse to positive depth",
                  depth_input_encoding="16-bit grayscale PNG; min/max normalized disparity",
                  depth_range=[float(depth.min()), float(depth.max())],
                  quality_improvement="not evaluated; successful PLY generation alone is not quality evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--depth", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=ROOT / "reports/inpainting-run.json")
    parser.add_argument("--size", type=int, default=192)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--extrapolate-border", action="store_true")
    parser.add_argument("--export-comparison", action="store_true", help="Export independent single-layer and edge-cut baselines before inpainting")
    parser.add_argument("--foreground-expansion", type=int, choices=range(0, 4), default=0, help="Expand near depth by 0..3 grid pixels before inpainting (comparison experiment)")
    parser.add_argument("--background-width", type=int, default=20, help="Synthesis width for both inpainting passes")
    parser.add_argument("--context-width", type=int, default=40, help="Context width for first pass")
    parser.add_argument("--context-width-2", type=int, default=20, help="Context width for second pass")
    parser.add_argument("--repair-plate", action="store_true")
    args = parser.parse_args()
    if not 64 <= args.size <= 960 or not 1 <= args.threads <= 16:
        parser.error("size must be 64..960 and threads 1..16")
    if not all(1 <= value <= 256 for value in (args.background_width, args.context_width, args.context_width_2)):
        parser.error("synthesis/context widths must be 1..256")
    report = {"checked_at_utc": datetime.now(timezone.utc).isoformat(),
              "status": "started", "image": str(args.image), "disparity": str(args.depth),
              "upstream": "https://github.com/vt-vl-lab/3d-photo-inpainting",
              "upstream_commit": subprocess.check_output(["git", "-C", str(UPSTREAM), "rev-parse", "HEAD"], text=True).strip(),
              "extrapolate_border": args.extrapolate_border}
    exit_code = 0
    began = time.perf_counter()
    try:
        run(args, report)
    except Exception as error:
        exit_code = 1
        report.update(status="failed", error=repr(error), traceback=traceback.format_exc())
        traceback.print_exc()
    finally:
        report["total_seconds"] = round(time.perf_counter() - began, 3)
        report["packages"] = {name: importlib.metadata.version(name) for name in
                              ("torch", "torchvision", "numpy", "networkx", "scipy", "scikit-image", "vispy", "moviepy", "transforms3d")}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2), flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
