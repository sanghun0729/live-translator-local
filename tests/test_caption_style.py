import gc
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import app
from caption_style import read_style


class CaptionStyleTests(unittest.TestCase):
    def test_invalid_and_partial_preferences(self):
        defaults = read_style(None)
        for count in (True, 0, 11, "3"):
            style = read_style(dict(count=count, ranks=[{"target": {"color": "#151A20", "size": 99}}]))
            self.assertEqual(style, defaults)
        self.assertTrue(read_style(dict(source=False, target=False))["target"])
        self.assertEqual(read_style(dict(count=10, ranks=[None]))["count"], 10)

    def test_caption_events_and_style_round_trip(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "PREFS", Path(folder)/"prefs.json"):
            root = tk.Tk()
            try:
                with patch.object(app.App, "refresh_devices"), patch.object(root, "after"):
                    ui = app.App(root)
                    for i in range(12):
                        ui.events.put((None, dict(kind="caption", original=f"source{i}", translation=f"line{i}",
                                                  delay=.2, dropped=0, partial=i == 11)))
                    ui.poll()
                    self.assertEqual(len(ui.caption_history), 10)
                    dialog = ui.open_caption_style()
                    dialog.count.set("10")
                    dialog.change_count()
                    dialog.flags["source"].set(True)
                    dialog.flags["newest_first"].set(True)
                    dialog.sizes["target"].set("20")
                    dialog.edit()
                    dialog.apply()
                    root.update()
                    self.assertEqual(read_style(json.loads(app.PREFS.read_bytes())["caption_style"]), ui.caption_style)
                    ui.show_overlay()
                    root.update()
                    c = ui.overlay.canvas
                    bounds = [c.bbox(f"rank{i}") for i in range(10)]
                    self.assertTrue(all(bounds))
                    self.assertTrue(all(a[3] < b[1] for a, b in zip(bounds, bounds[1:])))
                    self.assertLessEqual(bounds[-1][3], c.winfo_height())
                    self.assertIn("일부 인식 · line11", [c.itemcget(i,"text") for i in c.find_withtag("rank0")])
                    self.assertTrue(ui.history_view.find_withtag("rank9"))
                    ui.hide_overlay()
                    ui.show_overlay()
                    self.assertEqual(len(ui.caption_history), 10)
                    dialog = ui.open_caption_style()
                    dialog.load(read_style({}))
                    dialog.destroy()
                    self.assertEqual(ui.caption_style["count"], 10)
                    ui.apply_caption_style(read_style({}))
                    self.assertFalse(ui.overlay.canvas.find_withtag("rank1"))
                    ui.stop()
                    self.assertFalse(ui.caption_history)
            finally:
                root.destroy()
                gc.collect()
