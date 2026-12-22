"""Install the application-local engine; the launcher supplies a private CPython."""
from collections import deque
from importlib import metadata
import os
import site
import sysconfig
from pathlib import Path
import subprocess
import sys
import tempfile
import json
from urllib.parse import urlsplit
from contextlib import ExitStack
from updates import fetch_checked

from models import ROOT

DIST = ROOT / "distribution.json"
BASE = ROOT / ("engine-lock.txt" if DIST.is_file() else "requirements.txt")
NVIDIA = ROOT / "requirements-nvidia.txt"


def matches(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, version = line.split("==")
        try:
            if metadata.version(name) != version:
                return False
        except metadata.PackageNotFoundError:
            return False
    return True


def download_wheels(work, notify):
    """Only fetch the immutable Windows files specified by the verified app payload."""
    entries = json.loads(DIST.read_text(encoding="utf-8"))
    expected = set(BASE.read_text(encoding="utf-8").splitlines())
    if not entries or {e["name"] + "==" + e["version"] for e in entries} != expected or len(entries) != len(expected):
        raise ValueError("엔진 패키지 버전이 맞지 않습니다. 앱을 복구하세요.")
    for e in entries:
        name = e["filename"]
        url = urlsplit(e["url"])
        if (url.scheme != "https" or url.netloc != "files.pythonhosted.org"
                or not url.path.endswith("/" + name) or Path(name).name != name
                or ":" in name or not name.endswith(".whl")):
            raise ValueError("공식 PyPI 배포 파일이 아닙니다.")
    total = sum(e["size"] for e in entries)
    received = 0
    for entry in entries:
        def progress(fraction):
            rate = (received + fraction * entry["size"]) / total
            notify(f"PyPI 기본 엔진 · {entry['name']} · {rate:.0%}")
        fetch_checked(entry, work / entry["filename"], progress)
        received += entry["size"]


def install_engine(cuda, notify, *, repair_base=False):
    import msvcrt
    python = Path(sys.executable).with_name("python.exe")
    # The lock spans both ensurepip and pip, including retries from another window.
    with ExitStack() as stack, (Path(sys.prefix) / ".live-translator-install.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("다른 창에서 설치 중입니다. 완료 후 다시 확인하세요.") from exc
        try:
            commands = [(["-m", "ensurepip", "--upgrade"], "Python 패키지 관리자 준비")]
            sources = []
            if DIST.is_file() and (repair_base or not matches(BASE)):
                work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=sys.prefix)))
                download_wheels(work, notify)
                sources = ["--no-index", "--find-links", str(work)]
            for req in ([BASE, NVIDIA] if cuda else [BASE]):
                repair = req == BASE and repair_base
                if not repair and matches(req):
                    continue
                index = sources if req == BASE else ["--index-url", "https://pypi.org/simple"]
                commands.append((["-m", "pip", "--isolated", "--disable-pip-version-check", "install", *index,
                                  *(["--force-reinstall"] if repair else []),
                                  "--no-input", "--progress-bar", "off", "--only-binary=:all:", "-r", str(req)],
                                 "NVIDIA 라이브러리 설치" if req == NVIDIA else "번역 엔진 설치"))
            probe = "import ctranslate2, faster_whisper, numpy, onnxruntime, scipy.signal, pyaudiowpatch, sounddevice, sentencepiece"
            if cuda:
                probe += "; from engine import gpu_libraries; gpu_libraries()"
            commands.append((["-c", probe], "설치 파일 확인"))
            for argv, label in commands:
                notify(label + " 중…")
                tail = deque(maxlen=8)
                with subprocess.Popen([str(python), *argv], cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW,
                                      env=dict(os.environ, PYTHONIOENCODING="utf-8"), stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, encoding="utf-8", errors="replace") as proc:
                    for line in proc.stdout:
                        line = line.strip()
                        if line:
                            tail.append(line)
                        if line.startswith(("Collecting ", "Downloading ", "Installing collected packages")):
                            notify(label + (" · 파일 배치 중…" if line.startswith("Installing") else " · " + line.split()[1][:70]))
                    if proc.wait():
                        raise RuntimeError(label + " 실패\n" + "\n".join(tail)[-900:])
            # On first launch the private runtime has no site-packages directory yet.
            purelib = sysconfig.get_path("purelib")
            if purelib not in sys.path and Path(purelib).is_dir():
                site.addsitedir(purelib)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
