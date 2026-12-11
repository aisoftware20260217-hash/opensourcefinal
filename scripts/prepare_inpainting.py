"""Download inpainting state dictionaries with provenance and SHA-256 checks."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = "https://filebox.ece.vt.edu/~jbhuang/project/3DPhoto/model/"
MIRROR = "camenduru/3d-photo-inpainting"
FILES = ("edge-model.pth", "depth-model.pth", "color-model.pth")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, target, timeout=30):
    part = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=timeout) as source, part.open("wb") as output:
        while block := source.read(1024 * 1024):
            output.write(block)
    part.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-mirror", action="store_true", help="Allow an explicitly recorded third-party mirror if official host fails")
    parser.add_argument("--skip-official-probe", action="store_true", help="Use only after a separately recorded official-host failure")
    args = parser.parse_args()
    destination = ROOT / "vendor/3d-photo-inpainting/checkpoints"
    destination.mkdir(parents=True, exist_ok=True)
    report = {"official_base": OFFICIAL, "files": [], "mirror_is_third_party": True}
    report_path = ROOT / "reports/inpainting-weights.json"
    previous = {}
    if report_path.exists():
        previous = {entry["file"]: entry for entry in json.loads(report_path.read_text())["files"]}
    metadata = None
    for filename in FILES:
        target = destination / filename
        cached = previous.get(filename)
        if target.exists() and cached and sha256(target) == cached["sha256"]:
            if not args.allow_mirror and not cached["source"].startswith(OFFICIAL):
                raise RuntimeError("Cached third-party weights require --allow-mirror too")
            report["files"].append(dict(cached))
            print(f"Verified cached {filename}; retained original provenance", flush=True)
            continue
        entry = {"file": filename, "official_url": OFFICIAL + filename}
        try:
            if args.skip_official_probe:
                raise TimeoutError("Official server previously timed out; repeated probe explicitly skipped")
            # Without a verified manifest an existing file has no known source.
            download(entry["official_url"], target, timeout=10)
            entry["source"] = entry["official_url"]
        except Exception as error:
            entry["official_error"] = str(error)
            if not args.allow_mirror:
                raise
            if metadata is None:
                with urllib.request.urlopen(f"https://huggingface.co/api/models/{MIRROR}?blobs=true", timeout=30) as source:
                    metadata = json.load(source)
            commit = metadata["sha"]
            sibling = next(item for item in metadata["siblings"] if item["rfilename"] == filename)
            expected = sibling["lfs"]["sha256"]
            url = f"https://huggingface.co/{MIRROR}/resolve/{commit}/{filename}"
            entry.update(source=url, expected_sha256=expected, mirror_commit=commit)
            if not target.exists() or sha256(target) != expected:
                print(f"Downloading {filename} from recorded mirror", flush=True)
                download(url, target)
            if sha256(target) != expected:
                raise ValueError(f"SHA-256 mismatch for {filename}")
        entry.update(sha256=sha256(target), bytes=target.stat().st_size)
        report["files"].append(entry)
        print(f"Verified {filename}: {entry['bytes']} bytes", flush=True)
    path = ROOT / "reports/inpainting-weights.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
