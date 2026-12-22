"""Optional assets. No package installer, models or devices at import time."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid

import models

DATA = Path(os.environ["LOCALAPPDATA"]) / "LiveTranslatorLocal" / "radio"
STORE = DATA / "components"
PINS = Path(__file__).with_name("pins.json")
GGUF = "Hy-MT3-1.8B-Q8_0.gguf"
GROUPS = {
    "core": (
        "app/server",
        "app/glossary.json",
        "app/windows/game_catalog.json",
        "llama",
        "models/" + GGUF,
        "models/silero.onnx",
    ),
    "pocket": ("engine/Scripts", "p18.model", "p18.safetensors"),
    "cuda": ("acceleration",),
}
REQUIRED = {
    "core": (
        "llama/llama-server.exe",
        "models/" + GGUF,
        "models/silero.onnx",
        "app/server/hymt_translation.py",
        "app/server/faster_engine.py",
    ),
    "pocket": ("engine/Scripts/python.exe", "p18.model", "p18.safetensors"),
    "cuda": ("acceleration/ggml-cuda.dll", "acceleration/llama-server.exe"),
}


def pins():
    return json.loads(PINS.read_text("utf8"))


def directory(group):
    if group not in GROUPS:
        raise ValueError("지원하지 않는 구성입니다.")
    return STORE / group


def regular(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError("연결 폴더나 링크는 등록할 수 없습니다.")
    return path


def files(root, group, selected=None):
    for name in GROUPS[group]:
        if selected and group == "pocket" and name in ("p18.safetensors", "p18.model"):
            yield Path(name)
            continue
        base = regular(root / name)
        if not base.exists():
            raise ValueError(f"{name} 파일 또는 폴더가 필요합니다.")
        for path in sorted(base.rglob("*")) if base.is_dir() else (base,):
            regular(path)
            # The shared NVIDIA installation supplies CUDA and cuDNN on PATH.
            if group == "cuda" and path.name.lower().startswith(("cudnn", "cublas", "cudart", "nvrtc")):
                continue
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                yield path.relative_to(root)


def fingerprint(root, group, dest=None, selected=None):
    """Digest the complete ordered tree, including relative names and file boundaries."""
    tree = hashlib.sha256()
    total = 0
    sizes = {}
    for relative in files(root, group, selected):
        path = root / relative
        if selected and group == "pocket" and relative.name in ("p18.safetensors", "p18.model"):
            path = regular(Path(selected[relative.name]))
        if dest is not None:
            target = dest / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            path = target
        size = path.stat().st_size
        total += size
        name = relative.as_posix()
        if name in REQUIRED[group]:
            sizes[name] = size
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").digest()
        tree.update(name.encode("utf8") + b"\0" + digest)
    return dict(bytes=total, sha256=tree.hexdigest(), required=sizes)


def public(group):
    return regular(directory(group) / ".public").is_file()


def ready(group, verify=False):
    root = directory(group)
    try:
        if public(group):
            from . import downloads

            return downloads.valid(group, verify)
        spec = pins()[group]
        if regular(root / ".installed").read_text("ascii") != spec["sha256"]:
            return False
        if not all(regular(root / key).stat().st_size == length for key, length in spec["required"].items()):
            return False
        return not verify or fingerprint(root, group) == spec
    except (OSError, ValueError):
        return False


@contextmanager
def operation_lock():
    """Use the same account lock as the radio window, even across app installations."""
    import msvcrt

    regular(DATA).mkdir(parents=True, exist_ok=True)
    with regular(DATA / "window.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("다른 무전 창이나 설치가 실행 중입니다. 종료 후 다시 시도하세요.") from exc
        yield


def configured():
    return (DATA / "enabled").is_file()


def uninstall():
    enable(False)
    for key in GROUPS:
        remove(key)
    (DATA / "enabled").unlink(missing_ok=True)


def enabled():
    try:
        return (DATA / "enabled").read_text("ascii") == "1"
    except (OSError, ValueError):
        return False


def enable(value):
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / "enabled"
    regular(DATA)
    temp = regular(path.with_suffix(".tmp"))
    temp.write_text("1" if value else "0", encoding="ascii")
    temp.replace(path)


def remove(group):
    path = directory(group)
    regular(DATA)
    regular(STORE)
    if regular(path).exists():
        # Never follow a path from a preference or an imported file.
        if path.resolve().parent != STORE.resolve() or not (path / ".installed").is_file():
            raise ValueError("설치 기록을 확인할 수 없어 기존 폴더를 보존했습니다.")
        shutil.rmtree(path)
    cache = regular(STORE / (".download-" + group))
    if cache.is_dir() and (cache / ".owned").is_file():
        shutil.rmtree(cache)


def install(group, source, progress=lambda _: None, *, selected=None):
    root = directory(group)
    source = Path(source).resolve(strict=True)
    if group == "pocket" and (source / "pocket").is_dir():
        source /= "pocket"
    if group == "cuda" and source.name == "acceleration":
        source = source.parent
    regular(DATA)
    regular(STORE).mkdir(parents=True, exist_ok=True)
    regular(root)
    if source.is_relative_to(STORE.resolve()) or STORE.resolve().is_relative_to(source):
        raise ValueError("설치 대상과 분리된 원본 폴더를 선택하세요.")
    spec = pins()[group]
    if shutil.disk_usage(STORE).free < spec["bytes"]:
        raise ValueError("선택 구성의 임시 설치 공간이 부족합니다.")
    progress("파일 복사 및 SHA-256 검사 중…")
    staged = Path(tempfile.mkdtemp(dir=STORE))
    try:
        if fingerprint(source, group, staged, selected) != spec:
            raise ValueError("지원하는 버전과 파일이 다릅니다. 원본 구성과 버전을 확인하세요.")
        publish(root, staged, spec["sha256"])
    finally:
        if staged.exists():
            shutil.rmtree(staged)


def publish(root, staged, signature):
    regular(root)
    backup = STORE / uuid.uuid4().hex
    (staged / ".installed").write_text(signature, encoding="ascii")
    if root.exists():
        if not (root / ".installed").is_file():
            raise ValueError("알 수 없는 폴더를 덮어쓰지 않습니다.")
        root.rename(backup)
    try:
        staged.rename(root)
    except OSError:
        if backup.exists():
            backup.rename(root)
        raise
    if backup.exists():
        shutil.rmtree(backup)


def install_whisper(source, progress):
    """Prefer verified local files. Never overwrite a valid shared model."""
    folder = models.model_dir(models.TURBO)
    missing = models.needed(models.TURBO, verify=True)
    local = Path(source) / "models/whisper"
    if not missing:
        return
    if not local.is_dir():
        raise ValueError("공용 Whisper 모델을 먼저 설치하세요.")
    folder.mkdir(parents=True, exist_ok=True)
    for name in missing:
        entry = models.CATALOG[models.TURBO]["files"][name]
        progress("공용 Whisper 검사 · " + name)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as dst:
            tmp = Path(dst.name)
        try:
            shutil.copyfile(local / name, tmp)
            check = models.digest(entry)
            with tmp.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    check.update(chunk)
            if tmp.stat().st_size != entry["bytes"] or check.hexdigest() != entry["digest"]:
                raise ValueError("Whisper 모델 버전을 확인하세요.")
            tmp.replace(folder / name)
        finally:
            tmp.unlink(missing_ok=True)
