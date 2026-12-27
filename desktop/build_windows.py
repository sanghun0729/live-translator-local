"""Build the x64 single-file desktop distribution with stock CPython and Windows csc."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(sys.base_prefix)
VERSION = (ROOT / "VERSION").read_text().strip()


def pack(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as bundle:
        for name, file in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            bundle.writestr(info, file.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    return file_hash(path)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def engine_components():
    entries = json.loads((ROOT / "engine-windows.json").read_bytes())
    pins = set((ROOT / "engine-lock.txt").read_text().splitlines())
    if {e["name"] + "==" + e["version"] for e in entries} != pins or len(entries) != len(pins):
        raise ValueError("Update engine-windows.json for the pinned Windows wheels.")
    components = []
    for item in entries:
        name, version = item["name"], item["version"]
        components.append({"type": "library", "name": name, "version": version,
                           "purl": "pkg:pypi/" + name.lower().replace("_", "-") + "@" + version,
                           "hashes": [{"alg": "SHA-256", "content": item["sha256"]}],
                           "externalReferences": [{"type": "distribution", "url": item["url"]},
                                                  {"type": "source-distribution", "url": item["source"]}]})
    components.append({"type": "library", "name": "FFmpeg (PyAV Windows)", "version": "8.0-2",
                       "externalReferences": [{"type": "vcs", "url": "https://github.com/PyAV-Org/pyav-ffmpeg/tree/8.0-2"}]})
    return components


def app_delta(previous, payload, full, output):
    """Pack changed files only. The launcher verifies copied files against the new build."""
    if not previous:
        return "", "", 0, []
    if previous.resolve() in (full.resolve(), output.resolve()):
        raise ValueError("Store the previous app outside the output paths.")
    reused, changed = [], {}
    with zipfile.ZipFile(previous) as old:
        names = set(old.namelist())
        for name, path in sorted(payload.items()):
            if (name in names and old.getinfo(name).file_size == path.stat().st_size
                    and old.read(name) == path.read_bytes()):
                reused.append(name + "|" + file_hash(path))
            else:
                changed[name] = path
    if not reused or not changed:
        return "", "", 0, []
    digest = pack(output, changed)
    size = output.stat().st_size
    # Account for the EXE's extra manifest and avoid marginal updates.
    if size + 2 * sum(map(len, reused)) + 8192 >= full.stat().st_size:
        return "", "", 0, []
    return file_hash(previous), digest, size, reused


def sbom(components, runtime, sources, app, exe, delta=None):
    revision = "60064444db9d04915754d6fcf9ca80630ca6378b"
    components.append({"type": "library", "name": "improvement-translator", "version": revision,
                       "externalReferences": [{"type": "vcs", "url":
                           "https://github.com/sanghun0729/improvement-translator/tree/" + revision}]})
    snapshot = json.loads((ROOT / "desktop/squad-sync.json").read_bytes())
    components.append({"type": "library", "name": "squad-offline-rules", "version": snapshot["revision"]})
    for file in (runtime, sources, app, exe, delta, ROOT / "THIRD-PARTY.txt"):
        if file is None:
            continue
        components.append({"type":"file", "name":file.name, "version":VERSION,
                           "hashes":[{"alg":"SHA-256","content":file_hash(file)}]})
    import tkinter
    import ssl
    import sqlite3
    tk = tkinter.Tk()
    tk.withdraw()
    for name, version in [("CPython", sys.version.split()[0]), ("Tcl",tk.tk.call("info","patchlevel")),
                          ("Tk",tk.tk.call("package","provide","Tk")), ("OpenSSL",ssl.OPENSSL_VERSION),
                          ("SQLite",sqlite3.sqlite_version), ("pip (ensurepip)",__import__("ensurepip").version())]:
        components.append({"type":"library","name":name,"version":str(version)})
    tk.destroy()
    dlls = runtime_files()
    for name, path in sorted(dlls.items()):
        if name.lower().endswith((".dll", ".pyd")):
            components.append({"type":"file", "name":name, "hashes":[{"alg":"SHA-256","content":file_hash(path)}]})
    for line in (ROOT/"requirements-nvidia.txt").read_text().splitlines():
        name, version = line.split("==")
        components.append({"type":"library","scope":"optional","name":name,"version":version,
                           "purl":f"pkg:pypi/{name}@{version}"})
    # Pocket weights are obtained by the user after accepting the publisher's terms.
    components.append({"type": "machine-learning-model", "name": "Pocket TTS english_18m_2026-10",
                       "version": "db04f0e653473e5c7333c69686ac92b7460b0c1d", "scope": "optional",
                       "externalReferences": [{"type": "website", "url": "https://huggingface.co/kyutai/pocket-tts"}]})
    for group, entries in json.loads((ROOT/"radio/downloads.json").read_bytes()).items():
        for entry in entries:
            components.append({"type": "machine-learning-model" if entry["name"].endswith(".gguf") else "library",
                               "name": "radio/" + group + "/" + entry["name"], "version": entry["version"],
                               "scope": "optional", "hashes": [{"alg": "SHA-256", "content": entry["digest"]}],
                               "externalReferences": [{"type": "distribution", "url": entry["url"]}]})
    for key, data in json.loads((ROOT/"models.json").read_text(encoding="utf-8-sig")).items():
        url = data.get("source") or data.get("url") or f"https://huggingface.co/{data['repo']}/tree/{data['revision']}"
        components.append({"type":"library" if data.get("unpacked") or key in ("vulkan-runtime","bergamot-wasm","bergamot-node","tinyasr-wasm") else "machine-learning-model",
                           "name":key, "version":data["revision"], "scope":"optional",
                           "externalReferences":[{"type":"distribution","url":url}]})
        if "license" in data:
            components[-1]["licenses"] = [{"license":{"id":data["license"]}}]
        if "license" in data or data.get("unpacked"):
            for name, entry in data["files"].items():
                if name.endswith(".whl"):
                    package, version, _ = unquote(entry["url"].rsplit("/", 1)[-1]).split("-", 2)
                    components.append({"type":"library", "name":package.replace("_", "-"),
                                       "version":version, "scope":"optional",
                                       "hashes":[{"alg":"SHA-256", "content":entry["digest"]}],
                                       "externalReferences":[{"type":"distribution", "url":entry["url"]}]})
                    continue
                components.append({"type":"file", "name":key + "/" + name, "scope":"optional",
                                   "hashes":[{"alg":"SHA-256", "content":entry["digest"]}],
                                   "externalReferences":[{"type":"distribution","url":entry["url"]}]})
    bom = {"bomFormat":"CycloneDX", "specVersion":"1.6", "version":1,
           "metadata":{"component":{"type":"application","name":"Live Translator Local","version":VERSION}},
           "components":components}
    out = ROOT / "sbom.cdx.json"
    out.write_text(json.dumps(bom,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    shutil.copyfile(out,exe.parent/out.name)


def runtime_files():
    files = {name: BASE / name for name in ("LICENSE.txt", "python.exe", "pythonw.exe", "python3.dll", "python312.dll",
                                             "vcruntime140.dll", "vcruntime140_1.dll")}
    for folder in ("DLLs", "Lib", "tcl/tcl8", "tcl/tcl8.6", "tcl/tk8.6"):
        for file in (BASE / folder).rglob("*"):
            parts = file.relative_to(BASE).parts
            if (not file.is_file() or {"__pycache__", "site-packages", "test", "tests", "idlelib"} & set(parts)
                    or file.name.startswith("_test") or file.suffix in (".pyc", ".pdb")):
                continue
            files[file.relative_to(BASE).as_posix()] = file
    # App-local MSVC runtime, used by the native inference wheels on clean Windows.
    redist = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio"
    candidates = sorted(redist.glob("*/*/VC/Redist/MSVC/*/x64/Microsoft.VC*.CRT"))
    if not candidates:
        raise SystemExit("Install Visual Studio C++ Build Tools (x64 redistributable).")
    for file in candidates[-1].glob("*.dll"):
        files[file.name] = file
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--previous-app", type=Path, help="Verified previous release translator-app.zip")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
        raise SystemExit("Use Windows CPython 3.12 x64.")
    payload = {}
    for pattern in ("*.py", "capture/*.py", "radio/*.py", "radio/speech.ps1", "radio/pins.json", "radio/downloads.json", "VERSION", "models.json", "requirements*.txt", "engine-lock.txt", "assets/*", "notices/*.txt"):
        for file in ROOT.glob(pattern):
            if file.is_file():
                payload[file.relative_to(ROOT).as_posix()] = file
    dest = ROOT / "dist" / "LiveTranslatorLocal.exe"
    dest.parent.mkdir(exist_ok=True)
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        runtime = dest.parent / "python-win-x64.zip"
        delta = dest.parent / "translator-delta.zip"
        if args.previous_app and args.previous_app.resolve().parent == dest.parent.resolve() and args.previous_app.name.lower() in (
                "translator-app.zip", "translator-delta.zip", "python-win-x64.zip", "engine-win-x64.zip"):
            raise ValueError("Move the previous archive out of the build output paths.")
        app = dest.parent / "translator-app.zip"
        components = engine_components()
        payload["distribution.json"] = ROOT / "engine-windows.json"
        sources = dest.parent / "media-sources.zip"
        subprocess.run([sys.executable, str(ROOT / "desktop/media_sources.py")], check=True)
        payload["THIRD-PARTY.txt"] = ROOT / "THIRD-PARTY.txt"
        shutil.copyfile(ROOT / "THIRD-PARTY.txt", dest.parent / "THIRD-PARTY.txt")
        runtime_payload = runtime_files()
        rid = pack(runtime, runtime_payload)
        aid = pack(app, payload)
        prior, did, delta_size, reused = app_delta(args.previous_app, payload, app, delta)
        if not did:
            delta.unlink(missing_ok=True)
            delta = None
        else:
            print("App delta:", delta_size, "bytes,", len(reused), "files reused")
        source = (ROOT / "desktop/Launcher.cs").read_text(encoding="utf-8")
        # Check the bootstrap files on launch without scanning installed model weights or wheels.
        bootstrap = ("python.exe", "pythonw.exe", "python312.dll", "Lib/os.py",
                     "Lib/encodings/__init__.py", "Lib/tkinter/__init__.py", "DLLs/_tkinter.pyd",
                     "DLLs/tcl86t.dll", "DLLs/tk86t.dll", "tcl/tcl8.6/init.tcl", "tcl/tk8.6/tk.tcl")
        for marker, files in (("@RUNTIMEFILES@", {n: runtime_payload[n] for n in bootstrap}), ("@APPFILES@", payload)):
            entries = [json.dumps(f"{n}|{p.stat().st_size}") for n, p in sorted(files.items())]
            source = source.replace(marker, ", ".join(entries))
        source = source.replace("@PREVIOUS@", prior).replace("@DELTA@", did)
        source = source.replace("@DELTASIZE@", str(delta_size)).replace("@REUSED@", ", ".join(map(json.dumps, reused)))
        source = source.replace("@RUNTIME@", rid).replace("@APP@", aid).replace("@VERSION@", VERSION)
        source = source.replace("@RUNTIMESIZE@", str(runtime.stat().st_size)).replace("@APPSIZE@", str(app.stat().st_size))
        (temp / "Launcher.cs").write_text(source, encoding="utf-8-sig")
        subprocess.run([str(csc), "/nologo", "/optimize+", "/target:winexe", "/platform:x64",
                        "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.IO.Compression.dll",
                        "/win32icon:" + str(ROOT / "assets/app.ico"),
                        "/out:" + str(dest), str(temp / "Launcher.cs")], check=True)
    sbom(components, runtime, sources, app, dest, delta)
    print(dest, dest.stat().st_size, hashlib.sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
