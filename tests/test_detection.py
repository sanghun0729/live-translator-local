import gc
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import numpy as np

from app import App
from capture.continuous import LIVE_DEFAULTS, SpeechSegmenter, live_settings, saved_detection
from worker import CaptureControl


class DetectionTests(unittest.TestCase):
    def test_start_threshold_and_end_delay_reach_segmenter(self):
        rate = 16000
        for threshold, silence, expected in [(.012, .5, 1), (.05, .5, 0), (.012, 1., 0)]:
            with self.subTest(threshold=threshold, silence=silence):
                control = CaptureControl(LIVE_DEFAULTS)
                control.receive(json.dumps({"threshold": threshold, "silence": silence}))
                segmenter = SpeechSegmenter(rate, control.settings)
                speech = np.full(rate//2, .025, dtype=np.float32)
                quiet = np.zeros(rate//2, dtype=np.float32)
                events = segmenter.feed(np.concatenate((speech, quiet)), 1.)
                self.assertEqual(sum(k == "end" for k, _ in events), expected)
                if silence == 1.:
                    self.assertIn("end", [k for k, _ in segmenter.feed(quiet, 1.5)])
                self.assertEqual(segmenter.settings.max_seconds, 8)

    def test_background_below_start_does_not_repeat_clips(self):
        rate = 16000
        segmenter = SpeechSegmenter(rate, LIVE_DEFAULTS)
        for seconds, level, expected in ((.5, .04, 0), (20, .009, 1), (10, .009, 0)):
            events = segmenter.feed(np.full(round(rate*seconds), level, dtype=np.float32), seconds)
            clips = [clip for kind, clip in events if kind == "end"]
            self.assertEqual(len(clips), expected)
            if clips:
                self.assertLess(len(clips[0]["samples"]), rate)

    def test_legacy_or_invalid_preferences_use_live_defaults(self):
        for prefs in [{}, {"voice_silence": None}, {"voice_threshold": float("nan")}]:
            self.assertEqual(saved_detection(prefs), LIVE_DEFAULTS)

    def test_reset_cancel_and_apply_preserve_other_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"settings.json"
            old = {"voice_threshold": .04, "voice_silence": 1.5, "profile": "밀리터리 게임",
                   "overlay_rect": [20, 30, 500, 100]}
            path.write_text(json.dumps(old), encoding="utf-8")
            with patch("app.PREFS", path), patch.object(App, "refresh_devices"):
                root = tk.Tk()
                self.addCleanup(gc.collect)  # Finalize Tk variables on their owning thread.
                self.addCleanup(root.destroy)
                with patch.object(root, "after", new=lambda *args: None):
                    app = App(root)
                app.open_detection()
                self.assertEqual(app.detection.values(), live_settings(.04, 1.5))
                app.detection.voice_filter.set(True)
                app.detection.early_inference.set(True)
                app.detection.edge_recovery.set(True)
                self.assertTrue(app.detection.values().early_inference)
                self.assertTrue(app.detection.values().edge_recovery)
                app.detection.reset()
                self.assertFalse(app.detection.voice_filter.get())
                self.assertEqual(app.detection.values(), LIVE_DEFAULTS)
                app.close_detection()
                self.assertEqual(json.loads(path.read_bytes()), old)
                app.open_detection()
                app.detection.reset()
                app.apply_detection(app.detection.values())
                self.assertEqual(json.loads(path.read_bytes()), {**old, "voice_threshold": .012, "voice_silence": .5,
                                                                   "military_voice_filter": False,
                                                                   "early_inference": False, "edge_recovery": False})
                app.open_detection()
                self.assertEqual(app.detection.values(), LIVE_DEFAULTS)
                app.detection.early_inference.set(True)
                app.detection.edge_recovery.set(True)
                with patch.object(app, "send_control") as send:
                    app.apply_detection(app.detection.values())
                    send.assert_any_call(threshold=.012, silence=.5, voice_filter=False,
                                         early_inference=True, edge_recovery=True)
                app.open_detection()
                self.assertEqual(app.detection.values(), live_settings(.012, .5, True, True))
                app.close_detection()
