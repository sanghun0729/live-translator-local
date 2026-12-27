"""Install pinned local model files. Inference only checks local paths."""
import argparse
import hashlib
import json
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "models.json").read_text(encoding="utf-8-sig"))
MODELS = Path(os.environ.get("LIVE_TRANSLATOR_MODELS", ROOT / "models"))
MULTILINGUAL = ("tiny", "base", "small")
TURBO = "large-v3-turbo"
RADEON_EN = "base.en-q5_1"
COHERE = ("Cohere-Nano", "Cohere-2B")
TINYASR = ("TinyASR-R", "TinyASR-E")
SIZES = ("tiny", "base", RADEON_EN, "small", TURBO, *COHERE, *TINYASR)
TRANSLATORS = {"다국어 · NLLB": "nllb", "경량 · Bergamot": "bergamot"}


CUDA_MODES = ("cuda", "hybrid")
DEVICES = {"CPU": "cpu", "NVIDIA GPU": "cuda", "하이브리드 · NVIDIA": "hybrid", "하이브리드 · Radeon": "vulkan"}
GUIDE = {
    "cpu": "GPU를 게임에 남깁니다. 큰 모델은 CPU 부하와 자막 지연이 커질 수 있습니다.",
    "cuda": "인식과 번역을 NVIDIA에서 처리합니다. CPU 부담이 줄지만 게임과 VRAM을 나눠 씁니다.",
    "hybrid": "NVIDIA로 인식하고 CPU로 번역합니다. 번역용 VRAM을 아끼지만 CPU 부하가 늘어납니다.",
    "vulkan": "Radeon Vulkan으로 인식하고 CPU로 번역합니다. 내장 GPU는 RAM을 공유하며 Whisper만 지원합니다.",
}


def supports_bergamot(device, source, target):
    return device in ("cpu", "hybrid", "vulkan") and (source, target) == ("en", "ko")


def available_models(device, source="en"):
    if device in CUDA_MODES:
        return (*MULTILINGUAL, TURBO, *COHERE)
    if device == "vulkan" and source == "en":
        return ("tiny", "base", RADEON_EN, "small")
    if device == "cpu":
        return MULTILINGUAL + COHERE + (TINYASR if source == "en" else ())
    return MULTILINGUAL


def tinyasr_native():
    """Only use the verified Windows x64 build. Other installs use the upstream WASM."""
    dll = MODELS / "tinyasr-native" / CATALOG["tinyasr-wasm"]["revision"] / "tinyasr.dll"
    try:
        with dll.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest == "0248af0ae23dfc9466e00eccb4c883e4a259e96199009636dc4e0af1eb36ad88":
            return dll.resolve()
    except OSError:
        pass
    return None


def requirements(device, sizes, translator="nllb"):
    if translator not in TRANSLATORS.values() or (translator == "bergamot" and device not in ("cpu", "hybrid", "vulkan")):
        raise ValueError("Bergamot은 CPU 또는 하이브리드 영어→한국어에서 사용할 수 있습니다.")
    sizes = list(sizes)
    if any(size not in available_models(device) for size in sizes):
        raise ValueError("선택한 장치에서 지원하지 않는 음성 인식 모델입니다.")
    keys = ["ggml-" + size if device == "vulkan" else size for size in sizes]
    if any(size in COHERE for size in sizes):
        keys.extend(("cohere-lib", "cohere-cuda" if device in CUDA_MODES else "cohere-cpu"))
    if any(size in TINYASR for size in sizes):
        keys.append("tinyasr-vad")
        if not tinyasr_native():
            keys.extend(("tinyasr-wasm", "bergamot-node"))
    if keys:
        keys.extend(("bergamot-en-ko", "bergamot-wasm", "bergamot-node") if translator == "bergamot" else ("nllb",))
        if device == "vulkan":
            keys.append("vulkan-runtime")
    return list(dict.fromkeys(keys))


def model_dir(key):
    return MODELS / key / CATALOG[key]["revision"]


def installed(key):
    return not needed(key)


def digest(entry):
    if len(entry["digest"]) == 64:
        return hashlib.sha256()
    return hashlib.sha1(f"blob {entry['bytes']}\0".encode())


def needed(key, verify=False):
    missing = {}
    for name, entry in CATALOG[key]["files"].items():
        path = model_dir(key) / name
        try:
            present = path.stat().st_size == entry["bytes"] and path.is_file()
        except FileNotFoundError:
            present = False
        if present:
            if not verify:
                continue
            with path.open("rb") as src:
                if hashlib.file_digest(src, lambda: digest(entry)).hexdigest() == entry["digest"]:
                    continue
        missing[name] = entry["bytes"]
    return missing


def download_file(url, target, entry, notify, cancelled):
    import msvcrt

    partial = target.with_name(target.name + ".part")
    # A separate lock survives replacement of the completed file. Windows releases it on exit.
    with target.with_name(target.name + ".lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("다른 창에서 같은 모델을 설치 중입니다. 완료 후 다시 시도하세요.") from exc
        size = entry["bytes"]

        def valid(path):
            if not path.is_file() or path.stat().st_size != size:
                return False
            with path.open("rb") as src:
                return hashlib.file_digest(src, lambda: digest(entry)).hexdigest() == entry["digest"]

        if valid(target):
            return
        offset = partial.stat().st_size if partial.exists() else 0
        if offset >= size:
            if valid(partial):
                os.replace(partial, target)
                return
            partial.unlink()
            offset = 0
        if shutil.disk_usage(target.parent).free < size - offset:
            raise OSError(f"모델 폴더의 여유 공간이 부족합니다. {size-offset:,}바이트를 확보한 뒤 다시 시도하세요.")
        request = urllib.request.Request(url, headers={"Range": f"bytes={offset}-"} if offset else {})
        try:
            response = urllib.request.urlopen(request, timeout=90)
        except urllib.error.HTTPError as exc:
            if exc.code != 416 or not offset:
                raise
            exc.close()
            response = urllib.request.urlopen(url, timeout=90)
        expected_range = f"bytes {offset}-{size-1}/{size}"
        if offset and response.status == 206 and response.headers.get("Content-Range") != expected_range:
            response.close()
            response = urllib.request.urlopen(url, timeout=90)
            offset = 0
        with response as src:
            if src.status == 206:
                if src.headers.get("Content-Range") != f"bytes {offset}-{size-1}/{size}":
                    raise ValueError("다운로드 이어받기 범위를 확인할 수 없습니다. 다시 시도하세요.")
            else:
                offset = 0
            received = offset
            with partial.open("ab" if offset else "wb") as output:
                while block := src.read(1024 * 1024):
                    if cancelled():
                        raise InterruptedError("다운로드를 중단했습니다. 다시 설치하면 이어받습니다.")
                    if received + len(block) > size:
                        raise ValueError("모델 파일이 예상 용량을 초과했습니다. 다시 시도하세요.")
                    output.write(block)
                    received += len(block)
                    if received // (32 * 1024**2) != (received-len(block)) // (32 * 1024**2):
                        notify(f"{target.name}  {100 * received / size:.0f}%")
        if received != size:
            raise OSError("모델 다운로드가 중단되었습니다. 연결을 확인하고 설치를 다시 누르세요.")
        if not valid(partial):
            partial.unlink()
            raise ValueError("모델 파일 검증에 실패했습니다. 모델 설치를 다시 실행하세요.")
        os.replace(partial, target)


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
        url = entry.get("url") or spec.get("url") or f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{name}"
        download_file(url, target, entry, notify, cancelled)
    if spec.get("unpacked") and not cancelled():
        from cohere_asr import runtime
        runtime(key)
    if key == "bergamot-node" and not cancelled():
        from bergamot import node_executable
        node_executable()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("models", choices=CATALOG, nargs="+")
    for key in parser.parse_args().models:
        install(key)
