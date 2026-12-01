"""Install pinned local model files. Inference only checks local paths."""
import argparse
import hashlib
import json
import os
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "models.json").read_text(encoding="utf-8-sig"))
MODELS = Path(os.environ.get("LIVE_TRANSLATOR_MODELS", ROOT / "models"))
MULTILINGUAL = ("tiny", "base", "small")
TURBO = "large-v3-turbo"
RADEON_EN = "base.en-q5_1"
SIZES = ("tiny", "base", RADEON_EN, "small", TURBO)


def available_models(device, source="en"):
    if device == "cuda":
        return (*MULTILINGUAL, TURBO)
    if device == "vulkan" and source == "en":
        return ("tiny", "base", RADEON_EN, "small")
    return MULTILINGUAL


def requirements(device, sizes):
    sizes = list(sizes)
    if any(size not in available_models(device) for size in sizes):
        raise ValueError("선택한 장치에서 지원하지 않는 음성 인식 모델입니다.")
    keys = ["ggml-" + size if device == "vulkan" else size for size in sizes]
    if keys:
        keys.append("nllb")
        if device == "vulkan":
            keys.append("vulkan-runtime")
    return list(dict.fromkeys(keys))


def model_dir(key):
    return MODELS / key / CATALOG[key]["revision"]


def installed(key):
    path = model_dir(key)
    return all((path / name).is_file() and (path / name).stat().st_size == entry["bytes"]
               for name, entry in CATALOG[key]["files"].items())


def digest(entry):
    if len(entry["digest"]) == 64:
        return hashlib.sha256()
    return hashlib.sha1(f"blob {entry['bytes']}\0".encode())


def needed(key, verify=False):
    missing = {}
    for name, entry in CATALOG[key]["files"].items():
        path = model_dir(key) / name
        if path.is_file() and path.stat().st_size == entry["bytes"]:
            if not verify:
                continue
            with path.open("rb") as src:
                if hashlib.file_digest(src, lambda: digest(entry)).hexdigest() == entry["digest"]:
                    continue
        missing[name] = entry["bytes"]
    return missing


def install(key, notify=print, *, files=None, cancelled=lambda: False):
    spec = CATALOG[key]
    folder = model_dir(key)
    folder.mkdir(parents=True, exist_ok=True)
    for name in needed(key, verify=True) if files is None else files:
        if cancelled():
            raise InterruptedError("취소했습니다.")
        entry = spec["files"][name]
        target = folder / name
        notify(f"{key} · {name} ({entry['bytes'] / 1e6:.1f} MB)")
        if target.is_file() and target.stat().st_size == entry["bytes"]:
            with target.open("rb") as src:
                if hashlib.file_digest(src, lambda: digest(entry)).hexdigest() == entry["digest"]:
                    continue
        url = spec.get("url") or f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{name}"
        h = digest(entry)
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".part")
        try:
            with os.fdopen(fd, "wb") as output, urllib.request.urlopen(url, timeout=90) as src:
                received = 0
                while block := src.read(1024 * 1024):
                    if cancelled():
                        raise InterruptedError("취소했습니다.")
                    h.update(block)
                    output.write(block)
                    received += len(block)
                    if received % (32 * 1024**2) == 0:
                        notify(f"{key} · {name}  {100 * received / entry['bytes']:.0f}%")
            if h.hexdigest() != entry["digest"] or received != entry["bytes"]:
                raise ValueError(f"{key}/{name} 파일 검증 실패. 모델 설치를 다시 실행하세요.")
            os.replace(tmp, target)
        finally:
            Path(tmp).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("models", choices=CATALOG, nargs="+")
    for key in parser.parse_args().models:
        install(key)
