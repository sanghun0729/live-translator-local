import gc
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from app import App
from capture import program_input as program
from capture.devices import DeviceSelectionError
import worker


class ProgramTests(unittest.TestCase):
    def test_exact_path_and_one_root(self):
        path = r"C:\Games\Example.exe"
        rows = [(10, 1, path), (11, 10, path), (15, 1, r"D:\Other\Example.exe")]
        self.assertEqual(program.roots(rows, path.lower()), [10])
        self.assertEqual(program.roots(rows[2:], path), [])
        self.assertEqual(program.roots(rows + [(20, 1, path)], path), [10, 20])
        with self.assertRaises(DeviceSelectionError):
            program.reference("Example.exe")

    def test_program_never_opens_default_microphone_or_speaker(self):
        ref = program.reference(r"C:\Games\Example.exe")
        with patch("capture.program_input.ProgramStream") as factory, patch("capture.loopback.LoopbackStream") as speakers:
            factory.return_value.rate = 48000
            stream, rate = worker.open_input(ref, print)
            self.assertIs(stream, factory.return_value)
            self.assertEqual(rate, 48000)
            speakers.assert_not_called()

    def test_wait_without_mixing_and_report_only_changes(self):
        path = r"C:\Games\Example.exe"
        for rows in ([], [(1, 0, path), (2, 0, path)]):
            callback = Mock()
            stream = program.ProgramStream(program.reference(path), callback)
            with patch.object(program, "running", return_value=rows), \
                    patch.object(stream.stopped, "wait", side_effect=lambda _: stream.stopped.set()), \
                    patch("worker.emit") as emit:
                stream._run()
                previous = worker.report_program(stream, None)
                worker.report_program(stream, previous)
                emit.assert_called_once_with("program", message=stream.status, connected=False)
                callback.assert_not_called()

    def test_restore_and_switch_back(self):
        gc.collect()
        with tempfile.TemporaryDirectory() as td, patch("app.PREFS", Path(td)/"prefs.json"), \
                patch.object(App, "refresh_devices"), patch.dict(os.environ, LIVE_TRANSLATOR_EXE=""):
            root = tk.Tk()
            root.withdraw()
            try:
                with patch.object(root, "after"):
                    app = App(root)
                    ref = program.reference(r"C:\Games\Example.exe")
                    app.select_program(ref)
                    self.assertEqual(json.loads((Path(td)/"prefs.json").read_bytes())["input_ref"], ref)
                    app.options.clear()
                    app.input.set("")
                    app.events.put((None, dict(kind="devices", options={"speaker": {"name": "speaker"}},
                                               default="speaker")))
                    app.poll()
                    self.assertEqual(app.options[app.input.get()], ref)
                    app.input.set("speaker")
                    app.remember_input()
                    self.assertEqual(app.prefs["input_ref"]["name"], "speaker")
            finally:
                root.destroy()
                gc.collect()
