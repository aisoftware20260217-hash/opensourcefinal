"""Download pinned upstream assets. No model is downloaded at app runtime."""
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DEPTH_COMMIT = "a561b849ebae10a6f5ef49e26c83cbbcd36c71bf"
THREE_VERSION = "0.180.0"
MODEL_REVISION = "03876f8651c73a60fe4c2c48294e09fcb6838fcf"
MODEL_SHA256 = "715fade13be8f229f8a70cc02066f656f2423a59effd0579197bbf57860e1378"


def download(url, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    print(f"Downloading {destination.relative_to(ROOT)}", flush=True)
    try:
        with urllib.request.urlopen(url, timeout=120) as response, temporary.open("wb") as target:
            while data := response.read(1024 * 1024):
                target.write(data)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return hashlib.sha256(destination.read_bytes()).hexdigest()


def main():
    repository = ROOT / "vendor/Depth-Anything-V2"
    if not repository.exists():
        subprocess.run(["git", "clone", "https://github.com/DepthAnything/Depth-Anything-V2.git", str(repository)], check=True)
        subprocess.run(["git", "-C", str(repository), "checkout", DEPTH_COMMIT], check=True)
    commit = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip()
    if commit != DEPTH_COMMIT:
        raise RuntimeError(f"Expected upstream {DEPTH_COMMIT}; found {commit}")
    revision = MODEL_REVISION
    weights_url = f"https://huggingface.co/depth-anything/Depth-Anything-V2-Small/resolve/{revision}/depth_anything_v2_vits.pth"
    manifest = {"depth_anything_commit": commit, "model_revision": revision, "three_version": THREE_VERSION, "assets": {}}
    assets = {
        "checkpoints/depth_anything_v2_vits.pth": weights_url,
        "web/vendor/three.module.js": f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/build/three.module.js",
        "web/vendor/three.core.js": f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/build/three.core.js",
        "web/vendor/PLYLoader.js": f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/examples/jsm/loaders/PLYLoader.js",
        "web/vendor/THREE-LICENSE.txt": f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/LICENSE",
    }
    for name, url in assets.items():
        path = ROOT / name
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else download(url, path)
        if name.endswith("depth_anything_v2_vits.pth") and digest != MODEL_SHA256:
            raise RuntimeError("Small model checksum mismatch; remove the file and rerun setup")
        manifest["assets"][name] = {"url": url, "sha256": digest, "bytes": path.stat().st_size}
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/assets.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Assets ready", flush=True)


if __name__ == "__main__":
    main()
