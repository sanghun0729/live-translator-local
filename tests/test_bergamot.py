import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import unittest
from unittest.mock import patch

import models
from app import App
from model_manager import approval_text
from worker import main


class LightModeTests(unittest.TestCase):
    def test_install_plan_uses_only_selected_backend(self):
        keys = models.requirements("cpu", ["tiny", "base"], "bergamot")
        self.assertEqual(keys, ["tiny", "base", "bergamot-en-ko", "bergamot-wasm", "bergamot-node"])
        with tempfile.TemporaryDirectory() as folder, patch.object(models, "MODELS", Path(folder)):
            plan = {k: models.needed(k) for k in models.requirements("cpu", ["tiny"], "bergamot")}
            message = approval_text(plan)
            self.assertIn("157.6 MB", message)
            self.assertIn("248.6 MB", message)
            self.assertNotIn("nllb", plan)
        with self.assertRaises(ValueError):
            models.requirements("vulkan", ["tiny"], "bergamot")

    def test_language_device_and_legacy_preferences(self):
        with tempfile.TemporaryDirectory() as folder, patch("app.PREFS", Path(folder)/"prefs.json"), \
                patch.object(App, "refresh_devices"), patch.dict(os.environ, LIVE_TRANSLATOR_EXE=""):
            root = tk.Tk()
            try:
                root.withdraw()
                with patch.object(root, "after"):
                    app = App(root)
                self.assertEqual(app.translation_engine(), "nllb")
                app.translator.set("경량 · Bergamot")
                app.select_translator(None)
                self.assertEqual(app.translation_engine(), "bergamot")
                for field, value, reset in ((app.target, "일본어", "한국어"),
                                            (app.source, "한국어", "영어"),
                                            (app.device, "NVIDIA GPU", "CPU")):
                    field.set(value)
                    app.controls()
                    self.assertEqual(app.translation_engine(), "nllb")
                    self.assertTrue(app.translator.instate(["disabled"]))
                    field.set(reset)
                    app.controls()
                    self.assertEqual(app.translation_engine(), "bergamot")
                self.assertEqual(json.loads((Path(folder)/"prefs.json").read_bytes())["translator"], "경량 · Bergamot")
            finally:
                root.destroy()
                del app
                gc.collect()

    def test_unsupported_worker_combination_is_rejected_before_loading(self):
        with patch.object(sys, "argv", ["worker", "--source", "ko", "--target", "en", "--translator", "bergamot"]), \
                patch("worker.Engine") as engine, patch("worker.emit") as emit, self.assertRaises(SystemExit):
            main()
        engine.assert_not_called()
        self.assertIn("영어→한국어", emit.call_args.kwargs["message"])

    @unittest.skipUnless(os.name == "nt" and all(models.installed(k) for k in
                         ("bergamot-node", "bergamot-wasm", "bergamot-en-ko")), "optional local Bergamot installation")
    def test_offline_translation_and_parent_termination(self):
        # The parent is deliberately terminated while its pipe is open.
        code = ("from bergamot import Bergamot;import json,sys;"
                "b=Bergamot();print(json.dumps([b.proc.pid,b.translate(['Good morning.', 'Where is the library?'])]),flush=True);"
                "sys.stdin.read()")
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        with subprocess.Popen([sys.executable, "-u", "-c", code], cwd=models.ROOT, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, env=dict(os.environ, NODE_OPTIONS="--invalid-option")) as proc:
            guard = threading.Timer(60, proc.kill)
            guard.start()
            try:
                pid, captions = json.loads(proc.stdout.readline())
                self.assertEqual(len(captions), 2)
                self.assertIn("도서관", captions[1])
                handle = kernel.OpenProcess(0x100000, False, pid)
                self.assertTrue(handle)
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                    self.assertEqual(kernel.WaitForSingleObject(handle, 5000), 0)
                finally:
                    kernel.CloseHandle(handle)
            finally:
                guard.cancel()
                proc.kill()
