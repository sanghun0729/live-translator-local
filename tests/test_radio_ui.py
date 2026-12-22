"""The radio worker is optional. Never access real hotkeys, microphones, outputs or profiles."""

import gc
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch, Mock

import app
from radio import components, desktop, main, voice_profile
from test_radio_tools import tone


class RadioUI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        for obj, key, value in (
            (components, "DATA", self.path / "radio"),
            (components, "STORE", self.path / "radio/components"),
            (desktop, "DATA", self.path / "radio"),
            (app, "PREFS", self.path / "settings.json"),
        ):
            self.enterContext(patch.object(obj, key, value))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=temp.name))
        self.enterContext(patch.object(desktop, "endpoints", return_value={"WASAPI": 1}))
        self.root = tk.Tk()
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)

    def wait(self, ui):
        end = time.monotonic() + 4
        while ui.busy and time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(ui.busy)

    def test_default_off_and_coexistence(self):
        with (
            patch.object(app.App, "refresh_devices"),
            patch.object(self.root, "after"),
            patch("subprocess.Popen") as launch,
            patch.object(desktop, "Keys") as keys,
        ):
            a = app.App(self.root)
            self.assertIsNone(a.radio)
            self.assertFalse(components.configured())
            a.process = active_caption = Mock()
            a.base_ready = True
            a.open_radio()
            m = a.radio
            m.open()
            launch.assert_not_called()
            keys.assert_not_called()
            m.toggle()
            child = launch.return_value
            child.poll.return_value = None
            m.open()
            self.assertTrue(m.running())
            self.assertIs(a.process, active_caption)
            self.assertEqual(launch.call_args.args[0][-2:], ["-m", "radio"])
            m.toggle()
            self.assertFalse(components.enabled())
            child.stdin.close.assert_called_once()
            active_caption.terminate.assert_not_called()
            self.assertTrue(m.shutdown())
            self.assertTrue(components.configured())
            components.uninstall()
            self.assertFalse(components.configured())

    def test_cancel_review_and_change_halt_auto(self):
        ui = main.App(self.root, qa=True)
        self.root.update()
        self.assertFalse(ui.auto.get())
        ui.cfg.update(output="WASAPI", auto=True)
        ui.sync()
        self.enterContext(patch.object(ui, "say"))
        result = ("시험", "Test.", [])
        with patch.object(ui.models, "translate", return_value=result):
            ui.example()
            ui.translate()
            self.wait(ui)
            ui.say.assert_called_once()
            ui.translate()
            ui.cancel()
            self.wait(ui)
            ui.translate()
            ui.cfg["speed"] = 90
            self.wait(ui)
            ui.say.assert_called_once()
        with patch.object(ui.models, "translate", return_value=("시험", "Test.", ["number"])):
            ui.translate()
            self.wait(ui)
            ui.say.assert_called_once()
            self.assertIn("보류", ui.info.cget("text"))
            self.assertEqual(len(ui.history), 3)
        ui.configure()
        ui.settings.opts[1].set("F8")
        with patch.object(ui.settings, "alert") as alert:
            ui.settings.save()
            alert.assert_called_once()
        ui.settings.opts[1].set("F9")
        ui.settings.opts["output"].set("")
        ui.settings.save()
        self.assertFalse(ui.auto.get())

    def test_import_needs_consent_and_preserves_source(self):
        prior = voice_profile.Library(self.path / "JustTranslator/voice")
        name = prior.add("한국어", "test", tone())
        prior.choose(name, 100, "p18")
        before = prior.path.read_bytes()
        ui = main.App(self.root, qa=True)
        ui.configure(True)
        settings = ui.settings
        with (
            patch.object(components, "ready", return_value=True),
            patch("tkinter.messagebox.askyesno", return_value=False),
        ):
            settings.import_prev(True)
            self.assertIsNone(settings.new)
        with (
            patch.object(components, "ready", return_value=True),
            patch("tkinter.messagebox.askyesno", return_value=True),
        ):
            settings.import_prev(True)
            pick = settings.win.grab_current()
            button = next(w for w in pick.winfo_children() if w.winfo_class() == "TButton")
            button.invoke()
            settings.register()
            self.assertEqual(len(ui.lib.items), 1)
            settings.save()
            self.assertTrue(ui.cfg["voice"])
            self.assertFalse(ui.cfg["auto"])
            self.assertEqual(ui.lib.selected, ui.cfg["voice"])
        components.uninstall()
        self.assertEqual(before, prior.path.read_bytes())
        self.assertEqual(len(voice_profile.Library().items), 1)

    def test_windows_usable_with_broken_profile(self):
        path = voice_profile.home() / "profiles.bin"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"not decryptable")
        ui = main.App(self.root, qa=True)
        ui.sample()
        self.assertFalse(ui.cfg["voice"])
        self.assertIsNone(ui.raw())
        self.assertTrue(main.value(ui.right))
        with self.assertRaises(ValueError):
            ui.lib.add("영어", "QA", tone())
        self.assertEqual(path.read_bytes(), b"not decryptable")
