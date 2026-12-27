"""TinyASR is opt-in. No downloads, microphones, or personal audio in this suite."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

import models
import tinyasr
from engine import Engine
from mode_comparison import routes
from model_manager import approval_text
from models import TINYASR


class TinyASRTests(unittest.TestCase):
    def test_english_cpu_only(self):
        self.assertEqual(models.requirements("cpu", ["tiny"]), ["tiny", "nllb"])
        for name in TINYASR:
            self.assertIn(name, models.available_models("cpu", "en"))
            for source in ("ja", "ko", "zh"):
                self.assertNotIn(name, models.available_models("cpu", source))
            for device in ("cuda", "hybrid", "vulkan"):
                self.assertNotIn(name, models.available_models(device, "en"))
                with self.assertRaises(ValueError):
                    models.requirements(device, [name])
            self.assertEqual(list(routes(name, "en", "ko")), [("cpu", "nllb"), ("cpu", "bergamot")])

    def test_portable_download_plan(self):
        with patch.object(models, "tinyasr_native", return_value=None):
            keys = models.requirements("cpu", TINYASR, "bergamot")
            self.assertEqual(keys[:2], list(TINYASR))
            for key in ("tinyasr-wasm", "tinyasr-vad", "bergamot-node"):
                self.assertEqual(keys.count(key), 1)
            self.assertNotIn("nllb", keys)
            plan = {k: {n: f["bytes"] for n, f in models.CATALOG[k]["files"].items()} for k in keys}
            text = approval_text(plan)
            self.assertIn("GPL", text)
            self.assertIn("TinyASR-E", text)
            self.assertIn("압축 해제", text)
            self.assertNotIn("TinyASR-R", models.requirements("cpu", ["TinyASR-E"]))

    def test_native_skips_node_only_when_not_needed(self):
        with patch.object(models, "tinyasr_native", return_value=Path("verified.dll")):
            self.assertEqual(models.requirements("cpu", ["TinyASR-R"]), ["TinyASR-R", "tinyasr-vad", "nllb"])
            self.assertIn("bergamot-node", models.requirements("cpu", TINYASR, "bergamot"))

    def test_modified_files_rejected(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(models, "MODELS", Path(temp)):
            native = Path(temp) / "tinyasr-native" / models.CATALOG["tinyasr-wasm"]["revision"]
            native.mkdir(parents=True)
            (native / "tinyasr.dll").write_bytes(b"wrong")
            self.assertIsNone(models.tinyasr_native())
            with self.assertRaises(ValueError):
                tinyasr.checked("TinyASR-R")

    def test_bad_audio_or_language(self):
        for audio, source in (([0, 1], "ko"), ([[0]], "en"), ([np.nan], "en")):
            with self.assertRaises(ValueError):
                tinyasr.pcm_data(audio, source)

    def test_military_uses_one_pass(self):
        engine = Engine.__new__(Engine)
        engine.model = "TinyASR-R"
        engine.profile = "military"
        engine.map_name = engine.map_mode = None
        engine.radeon = False
        engine.asr = Mock()
        engine.asr.recognize.return_value = ("Enemy is capping the point.", 0)
        engine.rules = Mock()
        engine.rules.prepare.return_value = None
        engine.caption(np.zeros(16000), "en", "ko")
        engine.asr.recognize.assert_called_once()
        engine.rules.radio_recheck.assert_not_called()
        self.assertIsNone(engine.rules.prepare.call_args.kwargs["verify_first_half"])
        self.assertIn("RAAS", tinyasr.game_hint("Gorodok", "RAAS"))

    def test_installed_runtime_and_silence(self):
        if any(not models.installed(k) for k in ("tinyasr-wasm", "tinyasr-vad", "bergamot-node", *TINYASR)):
            self.skipTest("Optional local TinyASR assets missing")
        from faster_whisper.audio import decode_audio

        audio = decode_audio(str(models.ROOT / "assets/sample-en.flac"))
        for name in TINYASR:
            backends = [None]
            if native := models.tinyasr_native():
                backends.append(native)
            for dll in backends:
                with (
                    self.subTest(model=name, native=bool(dll)),
                    patch.object(models, "tinyasr_native", return_value=dll),
                ):
                    worker = tinyasr.load(name, 2)
                    try:
                        self.assertIn("game", worker.recognize(audio, "en")[0].lower())
                        self.assertEqual(worker.recognize(np.zeros(24000), "en"), ("", 0))
                    finally:
                        worker.close()
