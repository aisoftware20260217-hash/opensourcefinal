"""Depth Anything V2 Small, explicitly CPU-only, with lossless depth export."""
import io
import json
from pathlib import Path
import sys
import threading
import time

import cv2
import numpy as np
from PIL import Image, ImageOps
import torch

ROOT = Path(__file__).resolve().parents[1]
MODEL_LOCK = threading.Lock()
_model = None
Image.MAX_IMAGE_PIXELS = 24_000_000


def normalize_depth(depth):
    values = np.asarray(depth, dtype=np.float32)
    if values.ndim != 2 or not np.isfinite(values).all():
        raise ValueError("깊이 배열은 유한한 값의 2차원 배열이어야 합니다.")
    low, high = float(values.min()), float(values.max())
    return (values - low) / (high - low) if high > low else np.zeros_like(values)


def read_image(data, max_side=1280):
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > 24_000_000:
            raise ValueError("사진은 2,400만 화소 이하로 선택해 주세요.")
        if max(source.size) / min(source.size) > 4:
            raise ValueError("가로세로 비율이 4:1 이하인 사진을 선택해 주세요.")
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def get_model():
    global _model
    if _model is None:
        sys.path.insert(0, str(ROOT / "vendor/Depth-Anything-V2"))
        from depth_anything_v2.dpt import DepthAnythingV2
        from depth_anything_v2.util.transform import Resize, NormalizeImage, PrepareForNet

        class CPUModel(DepthAnythingV2):
            def image2tensor(self, raw_image, input_size=518):
                # Preserve upstream preprocessing, replacing its automatic GPU choice.
                sample = {"image": cv2.cvtColor(raw_image, cv2.COLOR_BGR2RGB) / 255.0}
                sample = Resize(input_size, input_size, resize_target=False, keep_aspect_ratio=True,
                                ensure_multiple_of=14, resize_method="lower_bound",
                                image_interpolation_method=cv2.INTER_CUBIC)(sample)
                sample = NormalizeImage(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])(sample)
                tensor = torch.from_numpy(PrepareForNet()(sample)["image"]).unsqueeze(0).to("cpu")
                return tensor, raw_image.shape[:2]

        torch.set_num_threads(4)
        model = CPUModel(encoder="vits", features=64, out_channels=[48, 96, 192, 384])
        weights = ROOT / "checkpoints/depth_anything_v2_vits.pth"
        if not weights.is_file():
            raise FileNotFoundError("모델 가중치가 없습니다. scripts/setup_assets.py를 먼저 실행하세요.")
        model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
        _model = model.to("cpu").eval()
    return _model


def run_depth(data, directory, input_size=392):
    if input_size not in (280, 392, 518):
        raise ValueError("input_size는 280, 392, 518 중 하나여야 합니다.")
    started = time.perf_counter()
    image = read_image(data)
    with MODEL_LOCK:
        load_started = time.perf_counter()
        model = get_model()
        load_seconds = time.perf_counter() - load_started
        infer_started = time.perf_counter()
        with torch.inference_mode():
            depth = model.infer_image(image, input_size=input_size).astype(np.float32)
        infer_seconds = time.perf_counter() - infer_started
    if depth.shape != image.shape[:2]:
        raise RuntimeError("사진과 깊이 지도 크기가 일치하지 않습니다.")
    normalized = normalize_depth(depth)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, array in (("image.png", image), ("depth.png", np.rint(normalized * 255).astype(np.uint8)),
                        ("depth16.png", np.rint(normalized * 65535).astype(np.uint16))):
        success, encoded = cv2.imencode(".png", array)
        if not success:
            raise RuntimeError(f"{name} 저장 실패")
        (directory / name).write_bytes(encoded.tobytes())
    np.save(directory / "depth.npy", depth, allow_pickle=False)
    manifest = {
        "schema_version": 1, "model": "Depth Anything V2 Small", "device": "cpu",
        "input_size": input_size, "width": image.shape[1], "height": image.shape[0],
        "depth_convention": "relative inverse depth; larger = nearer; not meters",
        "normalization": "per-image min-max, 0 far / 1 near",
        "raw_min": float(depth.min()), "raw_max": float(depth.max()),
        "model_load_seconds": round(load_seconds, 3), "inference_seconds": round(infer_seconds, 3),
        "total_seconds": round(time.perf_counter() - started, 3),
        "image": "image.png", "depth": "depth.png", "depth16": "depth16.png", "raw": "depth.npy",
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest
