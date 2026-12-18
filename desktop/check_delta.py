"""Test the actual launcher with an isolated local release mirror and temporary installs."""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Thread
import zipfile

DIST = Path(__file__).resolve().parents[1] / "dist"
# Redirect requests in this test process only. Never touch the user's install pointer.
RUN = r"""
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.Net;
public class LocalMirror : IWebRequestCreate {
    public static string Base;
    public WebRequest Create(Uri address) {
        return WebRequest.Create(Base + System.IO.Path.GetFileName(address.AbsolutePath));
    }
}
"@
[LocalMirror]::Base = $env:LT_MIRROR
if (![Net.WebRequest]::RegisterPrefix('https://github.com/', (New-Object LocalMirror))) { throw 'prefix' }
$type = [Reflection.Assembly]::LoadFile($env:LT_TEST_EXE).GetType('Launcher')
$install = $type.GetMethod('DownloadApp', [Reflection.BindingFlags]'Static, NonPublic')
$notify = [Action[string]]{param($s)}
$install.Invoke($null, @($env:LT_HOME, $notify))
"""


def main(previous):
    delta, full = "translator-delta.zip", "translator-app.zip"
    before = hashlib.sha256(previous.read_bytes()).hexdigest()
    after = hashlib.sha256((DIST / full).read_bytes()).hexdigest()
    requests = []
    with zipfile.ZipFile(DIST / full) as app, zipfile.ZipFile(DIST / delta) as patch:
        expected = {n: app.read(n) for n in app.namelist()}
        probe = next(n for n in sorted(set(expected) - set(patch.namelist())) if expected[n])

    class Mirror(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = self.path.lstrip("/")
            requests.append(name)
            if name not in (delta, full) or (name == delta and case == "unavailable"):
                self.send_error(404)
                return
            content = (DIST / name).read_bytes()
            if name == delta and case == "bad-digest":
                content = bytes([content[0] ^ 1]) + content[1:]
            self.send_response(200)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", 0), Mirror) as server, tempfile.TemporaryDirectory() as temp:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for case, files in [("normal", [delta]), ("repeat", []), ("fresh", [full]),
                                ("changed", [full]), ("missing", [full]),
                                ("unavailable", [delta, full]), ("bad-digest", [delta, full])]:
                home = Path(temp) / ("normal" if case == "repeat" else case)
                old = home / "app" / before[:20]
                new = home / "app" / after[:20]
                if case not in ("fresh", "repeat"):
                    with zipfile.ZipFile(previous) as prior:
                        prior.extractall(old)
                    (old / ".complete").write_text(before)
                    (old / "extra.py").write_text("unrelated")
                    if case == "changed":
                        (old / probe).write_bytes(bytes([expected[probe][0] ^ 1]) + expected[probe][1:])
                    if case == "missing":
                        (old / probe).unlink()
                requests.clear()
                env = dict(os.environ, LT_HOME=str(home), LT_TEST_EXE=str(DIST / "LiveTranslatorLocal.exe"),
                           LT_MIRROR=f"http://127.0.0.1:{server.server_port}/")
                subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", RUN],
                               env=env, check=True, timeout=45)
                assert requests == files, (case, requests, files)
                assert (new / ".complete").read_text() == after
                actual = {p.relative_to(new).as_posix(): p.read_bytes() for p in new.rglob("*")
                          if p.is_file() and p.name != ".complete"}
                assert actual == expected, case
                assert not list(new.parent.glob("*.tmp*"))
                print(case, requests, len(actual), "OK", flush=True)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("previous_app", type=Path)
    main(parser.parse_args().previous_app)
