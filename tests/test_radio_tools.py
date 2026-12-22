"""Synthetic-only tests. Sound devices and Windows profile storage are isolated."""

import sys, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
from radio import components, desktop as dm
from radio.local_engine import Models, ve, vp, vo, np, safe_result
from unittest.mock import Mock


def tone():
    a = np.zeros(24000 * 6, dtype=np.float32)
    a[24000:-24000] = np.sin(np.arange(96000) * 0.064) * 0.22
    return vp.pcm(a)


class Device:
    def __init__(self):
        self.rows = [
            dict(
                hostapi=0,
                name="phones",
                max_input_channels=0,
                max_output_channels=2,
                default_samplerate=48000,
            )
        ]
        self.frames = 0
        self.opened = False
        self.aborted = False

    def query_devices(self, i=None, *a):
        return self.rows if i is None else self.rows[i]

    def query_hostapis(self, i=None):
        host = {"name": "Windows WASAPI"}
        return host if i is not None else [host]

    def OutputStream(self, **k):
        assert k["device"] == 0 and k["channels"] == 2
        self.opened = True
        return self

    def WasapiSettings(self, **kw):
        pass

    def start(self):
        pass

    def close(self):
        pass

    def stop(self):
        pass

    def abort(self):
        self.aborted = True

    def write(self, b):
        self.frames += len(b)

    def stream(self, *args):
        args[-1](tone()[:48000])


class Local(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        for obj, key, path in [
            (components, "DATA", self.folder),
            (components, "STORE", self.folder / "components"),
            (dm, "DATA", self.folder),
        ]:
            context = patch.object(obj, key, path)
            context.start()
            self.addCleanup(context.stop)
        self.sd = Device()
        self.ref = dict(name="phones", hostapi="Windows WASAPI")

    def test_storage(self):
        c = dm.DEFAULT.copy()
        dm.save(c)
        self.assertEqual(c, dm.load())
        with self.assertRaises(ValueError):
            dm.save(dict(c, keys=["F8"] * 3))
        with self.assertRaises(ValueError):
            dm.save(dict(c, auto=True))
        (self.folder / "options.json").write_text("{}")
        self.assertEqual(c, dm.load())

    def test_encryption(self):
        raw = tone()
        lib = vp.Library()
        k = lib.add("영어", "QA", raw)
        self.assertNotIn(raw[54000:55000], lib.path.read_bytes())
        self.assertEqual(vp.Library().items[k], raw)
        with self.assertRaises(ValueError):
            lib.add("영어", "QA", raw)
        lib.delete(k)
        self.assertFalse(vp.Library().items)

    def test_silence(self):
        with self.assertRaises(ValueError):
            vp.quality(bytes(24000 * 12))
        with self.assertRaises(ValueError):
            Models().translate(np.zeros(32000))

    def test_guards(self):
        with self.assertRaises(ValueError):
            ve.sentence("한글")
        with self.assertRaises(ValueError):
            ve.sentence("A" * 221)
        with self.assertRaises(ValueError):
            safe_result("음성", {"text": "OK", "filtered_reason": "noise"})
        self.assertTrue(safe_result("안녕", {"text": "Hi"}, True)[2])
        self.assertTrue(safe_result("3분대", {"text": "Squad four", "quality_issues": ["number"]})[2])

    def test_wrong_device(self):
        with self.assertRaises(ValueError):
            vo.resolve(self.sd, None)
        self.sd.rows *= 2
        self.assertEqual({}, dm.endpoints("output", self.sd))
        with self.assertRaises(ValueError):
            vo.resolve(self.sd, self.ref)
        self.assertFalse(self.sd.opened)

    def play(self, speed, started, stop):
        vo.broadcast(self.sd, self.sd, None, "Ready.", speed, self.ref, stop, lambda: True, started)

    def test_speed(self):
        for speed in vp.SPEEDS:
            self.sd.frames = 0
            a = []
            self.play(speed, lambda: a.append(1), threading.Event())
            self.assertEqual(a, [1])
            self.assertAlmostEqual(self.sd.frames, 48000 * 100 / speed, delta=5)

    def test_cancel(self):
        event = threading.Event()
        with self.assertRaises(InterruptedError):
            self.play(100, event.set, event)
        self.assertTrue(self.sd.aborted)
        self.assertLessEqual(self.sd.frames, 1920)

    def test_changed_device(self):
        with self.assertRaisesRegex(ValueError, "출력"):
            self.play(100, lambda: self.sd.rows.clear(), threading.Event())
        self.assertTrue(self.sd.aborted)
        self.assertLessEqual(self.sd.frames, 1920)

    def test_no_microphone(self):
        with patch.dict(sys.modules, sounddevice=self.sd):
            with self.assertRaises(ValueError):
                dm.capture("missing", threading.Event(), threading.Event(), None)

    def test_input(self):
        sd = self.sd
        sd.rows[0].update(name="Mic", max_input_channels=1, max_output_channels=0)
        done = threading.Event()

        class In:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self, n):
                return np.full((n, 1), 0.1, dtype="float32"), False

        sd.InputStream = lambda **k: In()
        with patch.dict(sys.modules, sounddevice=sd):
            a = dm.capture("Mic", done, threading.Event(), lambda t, v: done.set() if t >= 0.6 else None)
            self.assertEqual(len(a), 9600)

    def test_disabled_fresh_repair_update_remove(self):
        c = components
        self.assertFalse(c.enabled())
        self.assertFalse(c.ready("pocket"))
        original = self.folder / "original"
        for name in ("engine/Scripts/python.exe", "p18.model", "p18.safetensors"):
            f = original / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"fixture")
        profile = vp.Library()
        profile.add("한국어", "synthetic", tone())
        dm.save(dm.DEFAULT)
        sizes = {"pocket": c.fingerprint(original, "pocket")}
        shared = self.folder / "models"
        shared.mkdir()
        (shared / "sample").write_bytes(b"shared")
        with patch.object(c, "pins", return_value=sizes):
            c.install("pocket", original)
            self.assertTrue(c.ready("pocket", verify=True))
            self.assertFalse(c.enabled())
            c.enable(True)
            self.assertTrue(c.enabled())
            c.enable(False)
            self.assertTrue(c.ready("pocket"))
            installed = c.directory("pocket") / "p18.model"
            installed.write_bytes(b"damage")
            self.assertFalse(c.ready("pocket", verify=True))
            c.install("pocket", original)
            self.assertTrue(c.ready("pocket"))
            (original / "p18.model").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                c.install("pocket", original)
            self.assertTrue(c.ready("pocket", verify=True))
            c.remove("pocket")
            self.assertFalse(c.ready("pocket"))
            self.assertEqual(b"shared", (shared / "sample").read_bytes())
            self.assertTrue(profile.path.exists())
            self.assertEqual(1, len(vp.Library().items))
            self.assertTrue((self.folder / "options.json").exists())
            self.assertTrue((original / "p18.model").is_file())
            (original / "p18.model").write_bytes(b"fixture")
            c.install("pocket", original)
            self.assertTrue(c.ready("pocket", verify=True))

    def test_missing_models_no_download_or_device_access(self):
        with (
            patch("models.installed", return_value=False),
            patch("models.install") as download,
            patch.object(dm, "capture") as mic,
        ):
            m = Models()
            with self.assertRaises(ValueError):
                m.translate("안녕")
            self.assertFalse(m.full)
            self.assertIsNone(m.voice.child)
            self.assertIsNone(m.windows.child)
            download.assert_not_called()
            mic.assert_not_called()

    def test_wav_and_noise(self):
        import wave

        path = self.folder / "test.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(tone())
        self.assertIn("통과", vp.quality(vp.read_wav(path)))
        with self.assertRaises(ValueError):
            vp.quality(vp.pcm(np.ones(24000 * 6) * 0.2))

    def test_wasapi_only(self):
        with self.assertRaises(ValueError):
            vo.resolve(self.sd, dict(self.ref, hostapi="MME"))
        self.assertFalse(self.sd.opened)

    def test_hotkey_conflict(self):
        from queue import Queue

        messages = Queue()
        user = Mock()
        user.PeekMessageW.return_value = 0
        user.RegisterHotKey.side_effect = [True, False, True]
        with patch.object(dm.ct.windll, "user32", user):
            keys = dm.Keys(lambda *args: messages.put(args))
            try:
                keys.updates.put(dm.DEFAULT["keys"])
                self.assertEqual(("keys", ["F9"]), messages.get(timeout=3))
            finally:
                keys.updates.put(None)
                keys.join(2)
            self.assertFalse(keys.is_alive())
            self.assertEqual(user.UnregisterHotKey.call_count, 2)
