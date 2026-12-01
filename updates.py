"""Public GitHub Releases update feed; stage and verify before replacing the launcher."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.error
import urllib.request

from models import ROOT

VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
REPO = "sanghun0729/live-translator-local"
FILENAME = "LiveTranslatorLocal.exe"
API = f"https://api.github.com/repos/{REPO}/releases/latest"


def version_parts(value):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", value):
        raise ValueError("릴리스 버전 형식을 확인할 수 없습니다.")
    return tuple(map(int, value.lstrip("v").split(".")))


def parse_release(data, current):
    tag = data["tag_name"]
    if data.get("draft") or data.get("prerelease") or version_parts(tag) <= version_parts(current):
        return None
    url = f"https://github.com/{REPO}/releases/download/{tag}/{FILENAME}"
    for asset in data.get("assets", []):
        digest = asset.get("digest") or ""
        if (asset["name"] == FILENAME and asset["browser_download_url"] == url and
                asset["state"] == "uploaded" and asset["size"] > 0 and re.fullmatch("sha256:[0-9a-f]{64}", digest)):
            return dict(tag=tag, notes=(data.get("body") or "등록된 변경 내용이 없습니다."),
                        url=url, size=asset["size"], sha256=digest[7:])
    raise ValueError("새 버전의 실행 파일을 아직 확인할 수 없습니다. 잠시 후 다시 확인하세요.")


def latest(current=VERSION):
    req = urllib.request.Request(API, headers={"User-Agent": "LiveTranslatorLocal/" + VERSION,
                                               "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            return parse_release(json.load(response), current)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def fetch_checked(release, path, progress):
    sha = hashlib.sha256()
    total = 0
    with path.open("wb") as out, urllib.request.urlopen(release["url"], timeout=60) as src:
        while chunk := src.read(512 * 1024):
            total += len(chunk)
            if total > release["size"]:
                raise ValueError("릴리스 파일 크기를 초과했습니다.")
            sha.update(chunk)
            out.write(chunk)
            progress(total / release["size"])
    if total != release["size"] or sha.hexdigest() != release["sha256"]:
        raise ValueError("릴리스 파일 검증에 실패했습니다. 다시 시도하세요.")


def stage_launcher(release, notify):
    folder = Path(os.environ["LOCALAPPDATA"]) / "LiveTranslatorLocal" / "updates" / release["tag"]
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder)
    os.close(fd)
    dest = folder / FILENAME
    try:
        fetch_checked(release, Path(tmp), lambda n: notify(f"업데이트 다운로드 · {n:.0%}"))
        os.replace(tmp, dest)
        return dest
    finally:
        Path(tmp).unlink(missing_ok=True)
