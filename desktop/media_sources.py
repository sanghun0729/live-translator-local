"""Pack original media sources only, never the installed DLLs or private model files."""
import hashlib
import json
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
CACHE = DIST / "source-cache"
MANIFEST = ROOT / "desktop/media-sources.json"


def matches(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def source(item):
    name = item["filename"]
    if Path(name).name != name or not item["url"].startswith("https://"):
        raise ValueError(name)
    path = CACHE / name
    if not matches(path, item["sha256"]):
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            partial = Path(tmp) / name
            urllib.request.urlretrieve(item["url"], partial)
            if not matches(partial, item["sha256"]):
                raise ValueError(f"Unexpected upstream archive for {name}")
            partial.replace(path)
    return path


def build():
    CACHE.mkdir(exist_ok=True, parents=True)
    entries = json.loads(MANIFEST.read_bytes())
    files = {"sources/" + item["filename"]: source(item) for item in entries}
    files["media-sources.json"] = MANIFEST
    files["THIRD-PARTY.txt"] = ROOT / "THIRD-PARTY.txt"
    for path in sorted((ROOT / "notices").glob("*.txt")):
        files["notices/" + path.name] = path
    with tempfile.TemporaryDirectory(dir=DIST) as tmp:
        archive = Path(tmp) / "media-sources.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as bundle:
            for name, path in files.items():
                bundle.writestr(zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0)), path.read_bytes())
        archive.replace(DIST / archive.name)


if __name__ == "__main__":
    build()
