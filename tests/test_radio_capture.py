import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import worker
from capture.continuous import LIVE_DEFAULTS, SpeechSegmenter, live_settings, saved_detection


def tone(ms, level=0):
    return np.full(ms * 16, level, np.float32)


class RadioCaptureTests(unittest.TestCase):
    def test_short_call_keeps_contiguous_edges_only(self):
        for level, expected_ms in ((.004, 60), (.1, 0), (0, 0)):
            signal = np.r_[tone(180), tone(40, level), tone(140, .004), tone(600, .08),
                           tone(120, .004), tone(20, level), tone(500)]
            # A loud neighbour before the start can itself trigger detection.
            def detect(recover):
                settings = live_settings(.012, .5, edge_recovery=recover)
                events = SpeechSegmenter(16000, settings).feed(signal, 10)
                return next(c for k, c in events if k == "end")

            old, new = detect(False), detect(True)
            self.assertEqual(new["released_at"], old["released_at"])
            self.assertEqual(new["spoken_at"], old["spoken_at"])
            self.assertEqual(len(new["samples"]) - len(old["samples"]), 16*expected_ms)
            offset = 640 if expected_ms else 0
            np.testing.assert_array_equal(new["samples"][offset:offset+len(old["samples"])], old["samples"])

    def test_detached_pulse_is_not_added(self):
        signal = np.r_[tone(180), tone(10, .004), tone(20), tone(150, .004),
                       tone(600, .08), tone(124, .004), tone(10), tone(6, .004), tone(500)]
        seg = SpeechSegmenter(16000, live_settings(.012, .5, edge_recovery=True))
        result = next(c for k, c in seg.feed(signal, 10) if k == "end")
        self.assertEqual(len(result["samples"]), (140 + 600 + 120) * 16)

    def test_quiet_speech_hint_requires_detector_and_clears_at_start(self):
        disabled = SpeechSegmenter(16000, LIVE_DEFAULTS)
        disabled.feed(tone(500, .005), 1)
        self.assertEqual(disabled.low_level_until, 0)
        detector = SimpleNamespace(reset=lambda: None, is_speech=lambda frame: True)
        segmenter = SpeechSegmenter(16000, LIVE_DEFAULTS, detector)
        segmenter.feed(tone(280, .005), 1)
        self.assertEqual(segmenter.low_level_until, 0)
        segmenter.feed(tone(20, .005), 1.02)
        self.assertAlmostEqual(segmenter.low_level_until, 6.02)
        segmenter.feed(tone(60, .04), 1.08)
        self.assertEqual(segmenter.low_level_until, 0)

    def test_one_attempt_and_unmodified_confirmed_audio(self):
        for wait in (.3, .5, .85, 2.5):
            signal = np.r_[tone(800, .1), tone(400), tone(540, .04), tone(2600)]
            def events(early):
                return SpeechSegmenter(16000, live_settings(.012, wait, early)).feed(signal, 6)
            trial = events(True)
            self.assertEqual(sum(k == "draft" for k, _ in trial), int(wait >= .5))
            baseline = [v for k, v in events(False) if k == "end"]
            final = [v for k, v in trial if k == "end"]
            self.assertEqual(len(baseline), len(final))
            for a, b in zip(baseline, final):
                self.assertEqual(a["released_at"], b["released_at"])
                np.testing.assert_array_equal(a["samples"], b["samples"])

    def test_live_settings_and_invalid_preferences(self):
        control = worker.CaptureControl(LIVE_DEFAULTS)
        control.receive(json.dumps(dict(threshold=.012, silence=.5, early_inference=True, edge_recovery=True)))
        self.assertEqual(control.settings, saved_detection(dict(early_inference=True, edge_recovery=True)))
        self.assertEqual(saved_detection(dict(early_inference="false", edge_recovery=1)), LIVE_DEFAULTS)

    def test_worker_reuses_only_confirmed_result(self):
        for mode in ("pause", "resume", "disconnect", "retry", "queued", "changed"):
            with self.subTest(mode=mode):
                self.check_worker(mode)

    def check_worker(self, mode):
        events, calls = [], []
        def send(samples, status=""):
            stream.cb(samples[:, None], len(samples), None, status)

        stream = SimpleNamespace(active=False, close=lambda: None)
        def start():
            if mode == "queued":
                send(np.r_[tone(600, .04), tone(500), tone(640, .04), tone(360)])
            else:
                send(np.r_[tone(600, .04), tone(360)])
        stream.start = start

        def open_input(_, callback):
            stream.cb = callback
            return stream, 16000

        def recognize(samples, source, target):
            calls.append(len(samples))
            if len(calls) == 1:
                if mode == "disconnect":
                    send(tone(0), worker.program_input.DISCONNECTED)
                elif mode == "resume":
                    send(np.r_[tone(400, .08), tone(600)])
                else:
                    if mode == "changed":
                        control.receive('{"threshold":0.012,"silence":0.5,"early_inference":false}')
                    send(tone(140))
                    if mode == "retry":
                        raise RuntimeError("temporary failure")
            return "text", str(len(calls))

        engine = SimpleNamespace(caption=recognize, device_name="cpu", warnings=(), partial=False)
        control = worker.CaptureControl(live_settings(.012, .5, True), voice_filter=False)
        with (patch.object(worker, "open_input", open_input),
              patch.object(worker, "emit", lambda kind, **kw: events.append((kind, kw))),
              self.assertRaisesRegex(RuntimeError, "입력 장치가 중지")):
            worker.listen(engine, None, "en", "ko", control)
        captions = [v for k, v in events if k == "caption"]
        self.assertEqual(len(calls), 2 if mode in ("resume", "queued", "retry", "changed") else 1)
        if mode == "disconnect":
            self.assertEqual(captions, [])
        elif mode == "queued":
            self.assertEqual([v["translation"] for v in captions], ["1", "2"])
            self.assertEqual(control.dropped, 0)
        else:
            self.assertEqual([v["translation"] for v in captions], [str(len(calls))])
            self.assertEqual(captions[0]["early"], mode == "pause")
            self.assertEqual(captions[0]["dropped"], 0)
