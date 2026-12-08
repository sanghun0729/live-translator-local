import gc
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import models
from app import App
from mode_comparison import ModeComparison, PRIORITIES, choose, routes


class PlacementTests(unittest.TestCase):
    def test_routing_and_download_sharing(self):
        self.assertEqual(models.requirements("hybrid", ["Cohere-Nano"]),
                         models.requirements("cuda", ["Cohere-Nano"]))
        self.assertEqual(models.requirements("hybrid", ["tiny"], "bergamot"),
                         models.requirements("cpu", ["tiny"], "bergamot"))
        self.assertIn("vulkan-runtime", models.requirements("vulkan", ["tiny"], "bergamot"))
        self.assertNotIn(("cuda", "bergamot"), routes("tiny", "en", "ko"))
        self.assertNotIn(("vulkan", "nllb"), routes("Cohere-Nano", "en", "ko"))
        self.assertEqual(list(routes(models.TURBO, "ko", "en")), [("cuda", "nllb"), ("hybrid", "nllb")])

    def test_priority_quality_and_latency_limits(self):
        keys = [("cpu", "nllb"), ("cuda", "nllb"), ("hybrid", "bergamot")]
        data = {k: dict(seconds=t, ratio=t/4, errors=0) for k,t in zip(keys, [1.4, .5, .3])}
        for priority, index in zip(PRIORITIES, [0, 2, 1, 2]):
            self.assertEqual(choose(data, priority)[0], keys[index])
        data[keys[0]]["errors"] = 2
        self.assertEqual(choose(data, PRIORITIES[0])[0], keys[2])
        for r in data.values():
            r["ratio"] = .8
        self.assertEqual(choose(data, PRIORITIES[0])[0], keys[2])
        for r in data.values():
            r["ratio"] = 1
        self.assertIsNone(choose(data, PRIORITIES[0])[0])

    def test_comparison_approval_and_application(self):
        gc.collect()
        with tempfile.TemporaryDirectory() as td, patch("app.PREFS", Path(td)/"prefs.json"), \
                patch.object(App, "refresh_devices"), patch.object(models, "MODELS", Path(td)), \
                patch.dict(os.environ, LIVE_TRANSLATOR_EXE=""):
            root = tk.Tk()
            root.withdraw()
            try:
                app = App(root)
                app.cuda_ready = app.base_ready = True
                d = ModeComparison(root, "tiny", 2, "en", "ko", True, "cpu", "nllb", "general", (), app.apply_mode)
                def wait():
                    end = time.monotonic()+5
                    while d.busy and time.monotonic()<end:
                        root.update()
                        time.sleep(.01)
                    self.assertFalse(d.busy)
                with patch("model_manager.messagebox.askyesno", return_value=False) as confirm, \
                        patch("model_manager.install") as install, patch.object(d, "measure") as measure:
                    d.prepare("test")
                    wait()
                    self.assertEqual(confirm.call_args.args[1].count("nllb"), 1)
                    install.assert_not_called()
                    measure.assert_not_called()
                def result(k):
                    if k[0] == "cuda":
                        raise RuntimeError("GPU busy")
                    t = .3 if k == ("hybrid", "bergamot") else 1
                    return dict(seconds=t, ratio=t/4, errors=0, words=11)
                with patch("model_manager.needed", return_value={}), patch.object(d, "measure", side_effect=result):
                    d.prepare("test")
                    wait()
                self.assertEqual(d.choice[0], "cpu")
                d.priority.set("부하 분산")
                d.rerank(None)
                self.assertEqual(d.choice, ("hybrid", "bergamot"))
                d.use_choice()
                self.assertEqual(app.device.get(), "하이브리드 · NVIDIA")
                self.assertEqual(app.translation_engine(), "bergamot")
                self.assertEqual(app.prefs["device"], app.device.get())
                app.cuda_ready = False
                self.assertFalse(app.engine_ready())
            finally:
                root.destroy()
                gc.collect()
