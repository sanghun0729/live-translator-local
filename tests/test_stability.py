"""말소리 판별, Whisper 환각 제거, 번역 캐시, 작업 로그."""
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from capture.continuous import LIVE_DEFAULTS, SpeechSegmenter
from capture.voice import SileroVoice
import engine
from engine import Engine
from worker import CaptureControl


def clips(segmenter, signal, rate):
    frame, ends = round(rate * .02), []
    for start in range(0, len(signal), frame):
        for kind, clip in segmenter.feed(signal[start:start + frame], start / rate):
            if kind == "end":
                ends.append(clip)
    return ends


class VoiceFilterTests(unittest.TestCase):
    rate = 48000

    def noise(self):
        rng = np.random.default_rng(0)
        t = np.arange(self.rate * 3) / self.rate
        chord = (.08*np.sin(2*np.pi*220*t) + .05*np.sin(2*np.pi*330*t)).astype(np.float32)
        rumble = (rng.standard_normal(self.rate * 3) * .05).astype(np.float32)
        gap = np.zeros(self.rate, np.float32)
        return np.concatenate((gap, chord, gap, rumble, gap))

    def test_loud_non_speech_starts_clips_only_without_filter(self):
        self.assertEqual(len(clips(SpeechSegmenter(self.rate, LIVE_DEFAULTS), self.noise(), self.rate)), 2)
        filtered = SpeechSegmenter(self.rate, LIVE_DEFAULTS, voice_detector=SileroVoice(self.rate))
        self.assertEqual(clips(filtered, self.noise(), self.rate), [])

    def test_filter_keeps_speech(self):
        from faster_whisper.audio import decode_audio
        speech = decode_audio(str(Path(__file__).parents[1] / "assets/sample-en.flac"), sampling_rate=self.rate)
        signal = np.concatenate((self.noise(), speech, np.zeros(self.rate, np.float32)))
        for rate, audio in ((self.rate, signal),):
            plain = clips(SpeechSegmenter(rate, LIVE_DEFAULTS), audio, rate)
            filtered = clips(SpeechSegmenter(rate, LIVE_DEFAULTS, voice_detector=SileroVoice(rate)), audio, rate)
            speech_only = [c for c in plain if c["spoken_at"] > 8]
            self.assertEqual(len(filtered), len(speech_only))
            for a, b in zip(filtered, speech_only):
                self.assertLess(abs(len(a["samples"]) - len(b["samples"])) / rate, .2)

    def test_control_toggles_filter(self):
        control = CaptureControl(LIVE_DEFAULTS)
        self.assertTrue(control.voice_filter)
        control.receive(json.dumps({"voice_filter": False}))
        self.assertFalse(control.voice_filter)


class HallucinationTests(unittest.TestCase):
    def segment(self, text, **values):
        return SimpleNamespace(text=text, tokens=[1, 2], **{"no_speech_prob": .1, "avg_logprob": -.3,
                                                           "compression_ratio": 1.2, **values})

    def engine(self, *segments):
        e = Engine.__new__(Engine)
        e.model, e.radeon = "tiny", False
        e.asr = MagicMock()
        e.asr.transcribe.return_value = (iter(segments), None)
        return e

    def test_known_phrases_are_dropped(self):
        for text in ("Thanks for watching!", " 시청해 주셔서 감사합니다.", "ご視聴ありがとうございました"):
            with self.subTest(text=text):
                self.assertEqual(self.engine(self.segment(text)).transcribe(np.zeros(16000), "en")[0], "")

    def test_real_lines_survive(self):
        text = "Thank you, enemy squad moving to the north."
        self.assertEqual(self.engine(self.segment(text)).transcribe(np.zeros(16000), "en")[0], text)

    def test_silent_or_looping_segments_are_dropped(self):
        e = self.engine(self.segment("Contact front.", no_speech_prob=.8, avg_logprob=-1.4),
                        self.segment("go go go go go go go go", compression_ratio=3.1),
                        self.segment("Rally on me."))
        self.assertEqual(e.transcribe(np.zeros(16000), "en")[0], "Rally on me.")


class TranslationCacheTests(unittest.TestCase):
    def test_repeated_lines_translate_once(self):
        e = Engine.__new__(Engine)
        e.translations = engine.OrderedDict()
        calls = []

        def translate(texts, source, target):
            calls.append(list(texts))
            return [None if t == "bad" else t.upper() for t in texts]

        e.translate_batch = translate
        self.assertEqual(e.decode_batch(["a", "b", "a"], "en", "ko"), ["A", "B", "A"])
        self.assertEqual(e.decode_batch(["b", "c", "bad"], "en", "ko"), ["B", "C", None])
        self.assertEqual(e.decode_batch(["bad"], "en", "ko"), [None])
        self.assertEqual(calls, [["a", "b"], ["c", "bad"], ["bad"]])
        self.assertEqual(e.decode_batch(["a"], "en", "ja"), ["A"])
        self.assertEqual(calls[-1], ["a"])

    def test_cache_is_bounded(self):
        e = Engine.__new__(Engine)
        e.translate_batch = lambda texts, s, t: list(texts)
        e.translations = engine.OrderedDict()
        e.CACHE_SIZE = 3
        for word in "abcde":
            e.decode_batch([word], "en", "ko")
        self.assertEqual([k[2] for k in e.translations], ["c", "d", "e"])


    def test_eviction_preserves_the_entire_current_batch(self):
        e = Engine.__new__(Engine)
        e.CACHE_SIZE = 2
        e.translations = engine.OrderedDict()
        e.translate_batch = lambda texts, s, t: list(texts)
        e.decode_batch(["a", "b"], "en", "ko")
        self.assertEqual(e.decode_batch(list("acda"), "en", "ko"), list("acda"))
        self.assertEqual([k[2] for k in e.translations], ["d", "a"])


class FilterRecoveryTests(unittest.TestCase):
    def test_model_cannot_modify_history(self):
        def predict(samples):
            samples[-64:] = 0
            return [.9]
        vad = SileroVoice(16000, model=predict)
        self.assertTrue(vad.is_speech(np.ones(512)))
        self.assertTrue(vad.buffer.all())

    def test_failed_model_reverts_to_volume(self):
        from capture.voice import LiveFilter
        vad = LiveFilter(16000)
        vad.model = MagicMock()
        vad.model.is_speech.side_effect = RuntimeError("inference")
        signal = np.r_[np.ones(8000)*.1, np.zeros(16000)]
        self.assertEqual(len(clips(SpeechSegmenter(16000, LIVE_DEFAULTS, vad), signal, 16000)), 1)
        self.assertTrue(vad.failed)
        vad.model.is_speech.assert_called_once()

    def test_independent_defaults(self):
        from capture.continuous import filter_enabled
        self.assertTrue(filter_enabled("general", {}))
        self.assertFalse(filter_enabled("military", {"voice_filter": True}))
        self.assertTrue(filter_enabled("military", {"military_voice_filter": True}))


class WorkerLogTests(unittest.TestCase):
    def test_log_rotates(self):
        import app
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "logs" / "worker.log"
            with patch.object(app, "WORKER_LOG", path):
                app.worker_log().close()
                path.write_bytes(b"x" * 50)
                app.worker_log(limit=10).close()
                self.assertTrue(path.with_suffix(".log.1").exists())
                self.assertLess(path.stat().st_size, 50)


if __name__ == "__main__":
    unittest.main()
