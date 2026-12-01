import hashlib
import tempfile
import time
import tkinter as tk
import unittest
import gc
from pathlib import Path
from unittest.mock import patch

import models
from benchmark import recommend, word_errors
from model_manager import ModelManager


class PlanningTests(unittest.TestCase):
    def test_shared_dependencies_once_and_format(self):
        self.assertEqual(models.requirements("cpu", ["tiny", "base"]), ["tiny", "base", "nllb"])
        self.assertEqual(models.requirements("vulkan", ["tiny", "base", "tiny"]),
                         ["ggml-tiny", "ggml-base", "nllb", "vulkan-runtime"])

    def test_device_and_language_scope(self):
        self.assertIn(models.TURBO, models.available_models("cuda", "ko"))
        self.assertNotIn(models.TURBO, models.available_models("cpu"))
        self.assertIn(models.RADEON_EN, models.available_models("vulkan", "en"))
        self.assertNotIn(models.RADEON_EN, models.available_models("vulkan", "ko"))
        self.assertNotIn(models.RADEON_EN, models.available_models("cuda"))
        self.assertEqual(models.requirements("vulkan", [models.RADEON_EN]),
                         ["ggml-base.en-q5_1", "nllb", "vulkan-runtime"])
        with self.assertRaises(ValueError):
            models.requirements("vulkan", [models.TURBO])
        self.assertIn("preprocessor_config.json", models.CATALOG[models.TURBO]["files"])

    def test_partial_and_same_length_corruption(self):
        files = {n: {"bytes": 4, "digest": hashlib.sha256(b"good").hexdigest()}
                 for n in ("present", "bad", "absent")}
        with tempfile.TemporaryDirectory() as tmp, patch.object(models, "MODELS", Path(tmp)), \
                patch.dict(models.CATALOG, {"sample": {"revision": "1", "files": files}}):
            folder = models.model_dir("sample")
            folder.mkdir(parents=True)
            (folder / "present").write_bytes(b"good")
            (folder / "bad").write_bytes(b"oops")
            self.assertEqual(models.needed("sample", verify=True), {"bad": 4, "absent": 4})

    def test_recommend_measured_successes_only(self):
        self.assertEqual(recommend({"tiny": {"ratio": .21}, "base": {"ratio": .49}})[0], "base")
        candidates = {"tiny": {"ratio": .21, "errors": 0}, "base": {"ratio": .49, "errors": 1},
                      "small": {"ratio": .8, "errors": 0}}
        self.assertEqual(recommend(candidates)[0], "tiny")
        candidates["base"]["errors"] = 0
        self.assertEqual(recommend(candidates)[0], "tiny")
        candidates["tiny"]["errors"] = 2
        self.assertEqual(recommend(candidates)[0], "base")
        self.assertEqual(word_errors("we are ready for our game".split(), "we ready for this game now".split()), 3)
        self.assertEqual(recommend({"base": {"ratio": .81}, "tiny": {"ratio": .71}})[0], "tiny")
        self.assertIsNone(recommend({"tiny": {"ratio": 1.1}})[0])
        self.assertIsNone(recommend({})[0])


class ManagerFlowTests(unittest.TestCase):
    def setUp(self):
        # Collect widgets from the previous test before starting a worker thread.
        gc.collect()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(models, "MODELS", Path(self.tmp.name)))
        self.dialog = ModelManager(self.root, "cpu", "CPU", 2, "tiny", lambda _: None)

    def wait_idle(self):
        until = time.monotonic() + 5
        while self.dialog.busy and time.monotonic() < until:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(self.dialog.busy)

    def test_decline_never_installs_or_runs(self):
        with patch("model_manager.messagebox.askyesno", return_value=False) as confirm, \
                patch("model_manager.install") as download, patch("model_manager.test_one") as run:
            self.dialog.prepare("test")
            self.wait_idle()
            message = confirm.call_args.args[1]
            self.assertIn("708.2 MB", message)
            self.assertIn("nllb", message)
            download.assert_not_called()
            run.assert_not_called()

    def test_approved_plan_only_downloads_selected_dependencies(self):
        with patch("model_manager.messagebox.askyesno", return_value=True), \
                patch("model_manager.install") as download, patch("model_manager.test_one", return_value={
                    "ratio": .2, "seconds": .8, "errors": 0, "words": 11}):
            self.dialog.prepare("test")
            self.wait_idle()
            self.assertEqual([c.args[0] for c in download.call_args_list], ["tiny", "nllb"])
            self.assertEqual(self.dialog.choice, "tiny")

    def test_installed_models_test_offline_and_partial_failures(self):
        self.dialog.checked["base"].set(True)
        with patch("model_manager.needed", return_value={}), patch("model_manager.messagebox.askyesno") as confirm, \
                patch("model_manager.install") as download, patch("model_manager.test_one", side_effect=[
                    RuntimeError("device error"), {"ratio": .4, "seconds": 1.6, "errors": 1, "words": 11}]):
            self.dialog.prepare("test")
            self.wait_idle()
            download.assert_not_called()
            confirm.assert_not_called()
            self.assertIn("실패", self.dialog.scores["tiny"].get())
            self.assertEqual(self.dialog.choice, "base")
