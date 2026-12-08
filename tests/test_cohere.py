import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import models
from benchmark import recommend
from cohere_asr import runtime
from model_manager import approval_text


class CohereTests(unittest.TestCase):
    def test_optional_per_device(self):
        for language in ("en", "ko", "ja", "zh"):
            for model in models.COHERE:
                for device in ("cpu", "cuda"):
                    self.assertIn(model, models.available_models(device, language))
                    self.assertEqual(models.requirements(device, [model]),
                                     [model, "cohere-lib", "cohere-" + device, "nllb"])
                self.assertNotIn(model, models.available_models("vulkan", language))
                with self.assertRaises(ValueError):
                    models.requirements("vulkan", [model])
        self.assertEqual(models.requirements("cpu", ["tiny"]), ["tiny", "nllb"])

    def test_shared_download_and_recommendation(self):
        keys = models.requirements("cpu", models.COHERE, "bergamot")
        self.assertEqual(keys.count("cohere-cpu"), 1)
        self.assertNotIn("nllb", keys)
        self.assertIn("bergamot-en-ko", keys)
        plan = {k: {n: f["bytes"] for n, f in models.CATALOG[k]["files"].items()} for k in keys}
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, LOCALAPPDATA=td):
            self.assertIn("실행 캐시", approval_text(plan))
        self.assertEqual(recommend({"Cohere-Nano": dict(errors=0, ratio=.4),
                                    "tiny": dict(errors=1, ratio=.2)})[0], "Cohere-Nano")

    def test_verified_cache_is_atomic(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, LOCALAPPDATA=td), \
                patch.object(models, "MODELS", Path(td)), patch.dict(models.CATALOG):
            entry = {"digest": "0" * 64}
            models.CATALOG["example"] = dict(revision="test", unpacked=50, files={"lib.whl": entry})
            path = models.model_dir("example") / "lib.whl"
            path.parent.mkdir(parents=True)
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("lib/example.py", "ok")
            with self.assertRaises(ValueError):
                runtime("example")
            self.assertFalse(list(Path(td).rglob(".ready")))
            entry["digest"] = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual((runtime("example") / "lib/example.py").read_text(), "ok")
            self.assertEqual(runtime("example"), runtime("example"))

    @unittest.skipUnless(os.name == "nt" and all(models.installed(k) for k in
                         models.requirements("cpu", ["Cohere-Nano"])), "optional Nano CPU installation")
    def test_offline_caption(self):
        from engine import Engine
        engine = Engine("Cohere-Nano", "cpu", 2)
        self.addCleanup(engine.asr.close)
        original, translated = engine.caption(models.ROOT / "assets/sample-en.flac", "en", "ko")
        self.assertIn("game", original.lower())
        self.assertRegex(translated, "[가-힣]")
