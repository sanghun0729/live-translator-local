"""Regression for Windows model initialization and GUI stop with a redirected stdin."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

from models import ROOT, installed


@unittest.skipUnless(os.name == "nt" and installed("tiny") and installed("nllb"),
                     "Windows and installed tiny/NLLB models required")
class SessionTests(unittest.TestCase):
    def test_open_control_pipe_during_model_load(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "silence.wav"
            with wave.open(str(path), "wb") as audio:
                audio.setparams((1, 2, 16000, 0, "NONE", ""))
                audio.writeframes(bytes(32000))
            cmd = [sys.executable, "worker.py", "--gui-session", "--file", str(path)]
            with subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                # communicate() closes stdin early and would bypass the load being tested.
                try:
                    proc.wait(timeout=60)
                    self.assertEqual(proc.returncode, 0)
                    event = json.loads(proc.stdout.read())
                    self.assertEqual(event["kind"], "file")
                    self.assertIsNone(event["caption"])
                finally:
                    proc.stdin.close()
                    proc.wait(timeout=5)

    def test_gui_close_releases_worker(self):
        cmd = [sys.executable, "-u", "-c",
               "import msvcrt, sys; from worker import watch_gui; "
               "print('ready', flush=True); watch_gui(msvcrt.get_osfhandle(sys.stdin.fileno()))"]
        with subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                self.assertEqual(proc.stdout.readline().strip(), b"ready")
            finally:
                proc.stdin.close()
            self.assertEqual(proc.wait(timeout=5), 0)
