"""Pinned upstream downloads. No user tokens, index resolution or private installer."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import models

from . import components as c
from .voice_engine import MODELS

CATALOG = json.loads(Path(__file__).with_name("downloads.json").read_bytes())
APPROVAL = "https://huggingface.co/kyutai/pocket-tts/tree/db04f0e653473e5c7333c69686ac92b7460b0c1d/languages/english_18m_2026-10"
APPROVED = {"p18.safetensors": (111728528, MODELS["p18"][2]), "p18.model": (59339, MODELS["p18"][5])}
BIN = {"core": "llama", "cuda": "acceleration"}


def sizes(group):
    entries = CATALOG[group]
    network = sum(x["bytes"] for x in entries)
    if group == "pocket":
        # pip stages its target on the system temp volume before moving it.
        return network, 1_700_000_000
    return network, network + sum(sum(x.get("extract", {}).values()) for x in entries)


def signature(group):
    return hashlib.sha256(
        json.dumps([CATALOG[group], APPROVED if group == "pocket" else None], sort_keys=True).encode()
    ).hexdigest()


def matches(path, size, digest=None):
    if not c.regular(path).is_file() or path.stat().st_size != size:
        return False
    if digest is None:
        return True
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def valid(group, verify):
    root = c.regular(c.directory(group))
    return c.regular(root / ".installed").read_text("ascii") == signature(group) and complete(
        root, group, verify
    )


def complete(root, group, verify):
    if group == "pocket":
        if not all(matches(root / name, n, h if verify else None) for name, (n, h) in APPROVED.items()):
            return False
        return all(
            c.regular(root / "lib" / name).is_file()
            for name in (
                "pocket_tts/__init__.py",
                "torch/__init__.py",
                "torch/lib/torch_cpu.dll",
                "pocket_tts/config/english_18m_2026-10.yaml",
            )
        )
    for entry in CATALOG[group]:
        if "extract" in entry:
            if not all(matches(root / BIN[group] / name, n) for name, n in entry["extract"].items()):
                return False
        elif not matches(root / "models" / c.GGUF, entry["bytes"], entry["digest"] if verify else None):
            return False
    return True


def extract(archive, folder, expected):
    folder.mkdir()
    with zipfile.ZipFile(archive) as z:
        for name, size in expected.items():
            if (
                Path(name).name != name
                or name in (".", "..")
                or ":" in name
                or z.getinfo(name).file_size != size
            ):
                raise ValueError("실행 파일 목록과 압축 파일이 다릅니다.")
            with z.open(name) as src, (folder / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)


def install_runtime(stage, wheels):
    lib = stage / "lib"
    for args in (
        [
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-index",
            "--no-deps",
            "--no-compile",
            "--target",
            lib,
            *wheels,
        ],
        [
            "-I",
            "-S",
            "-B",
            "-c",
            "import sys;sys.path.insert(0,sys.argv[1]);import torch,pocket_tts;assert hasattr(pocket_tts,'TTSModel')",
            lib,
        ],
    ):
        try:
            subprocess.run(
                [Path(sys.executable).with_name("python.exe"), *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=420,
                check=True,
            )
        except subprocess.SubprocessError as ex:
            raise RuntimeError(
                "Pocket 실행 환경 설치 실패 · 메인 번역 엔진, 저장 공간과 Windows 경로 길이를 확인하세요."
            ) from ex


def install(group, progress, cancelled, selected=None):
    root = c.directory(group)
    c.regular(c.DATA)
    c.regular(c.STORE).mkdir(parents=True, exist_ok=True)
    c.regular(root)
    cache = c.regular(c.STORE / (".download-" + group))
    if not cache.exists():
        cache.mkdir()
        (cache / ".owned").touch()
    if not c.regular(cache / ".owned").is_file():
        raise ValueError("알 수 없는 임시 폴더입니다.")

    def check():
        if cancelled():
            raise InterruptedError("설치를 취소했습니다. 다시 설치하면 다운로드를 이어받습니다.")

    check()
    entries = CATALOG[group]
    paths = [cache / unquote(urlsplit(x["url"]).path.split("/")[-1]) for x in entries]
    space = sizes(group)[1]
    for target, entry in zip(paths, entries):
        for part in (
            target,
            target.with_name(target.name + ".part"),
            target.with_name(target.name + ".lock"),
        ):
            c.regular(part)
        space -= min(
            entry["bytes"],
            max(
                (p.stat().st_size for p in (target, target.with_name(target.name + ".part")) if p.is_file()),
                default=0,
            ),
        )
    if shutil.disk_usage(cache).free < space:
        raise ValueError(f"임시 설치 공간이 부족합니다. {space / 1e6:,.0f} MB가 필요합니다.")
    with tempfile.TemporaryDirectory(dir=c.STORE) as temp:
        stage = Path(temp)
        if group == "pocket":
            for name, (size, digest) in APPROVED.items():
                source = c.regular(Path(selected[name])) if selected else root / name
                if not matches(source, size):
                    raise ValueError("승인받은 영어 18.2M 모델과 토크나이저를 선택하세요.")
                shutil.copyfile(source, stage / name)
                if not matches(stage / name, size, digest):
                    raise ValueError("승인 파일의 SHA-256이 다릅니다. 영어 18.2M 버전을 확인하세요.")
        for i, (target, entry) in enumerate(zip(paths, entries), 1):
            check()
            progress(f"{i}/{len(entries)} · {entry['name']} 확인 및 다운로드")
            shared = None
            if entry["name"] == "torch":
                shared = models.model_dir("cohere-cpu") / "cpu.whl"
            if entry["name"] == c.GGUF:
                shared = root / "models" / c.GGUF
            if shared and matches(shared, entry["bytes"], entry["digest"]):
                shutil.copyfile(shared, target)
            models.download_file(entry["url"], target, entry, progress, cancelled)
            check()
            if "extract" in entry:
                extract(target, stage / BIN[group], entry["extract"])
            elif group == "core":
                (stage / "models").mkdir()
                target.replace(stage / "models" / c.GGUF)
        if group == "pocket":
            progress("Pocket 전용 Python 패키지 설치 및 동작 확인 중…")
            install_runtime(stage, paths)
        check()
        if not complete(stage, group, False):
            raise ValueError("필수 파일을 찾을 수 없어 기존 구성을 유지했습니다.")
        (stage / ".public").touch()
        c.publish(root, stage, signature(group))
    shutil.rmtree(cache, ignore_errors=True)
