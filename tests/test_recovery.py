import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from capture.devices import restored_input
from models import download_file
from worker import devices, failure_message


class DeviceRecoveryTests(unittest.TestCase):
    def test_moved_device_and_legacy_label(self):
        for prefix, suffix in (("스피커 소리 · ", ""), ("", ", Windows WASAPI")):
            label = prefix + "[2] Headset" + suffix
            moved = prefix + "[7] Headset" + suffix
            ref = {"index": 7, "name": "Headset", "hostapi": "WASAPI"}
            options = {moved: ref, "Windows 기본 입력": None}
            self.assertEqual(restored_input(options, label), moved)
            self.assertEqual(restored_input(options, label, dict(ref, index=2)), moved)
            options[prefix + "[8] Headset" + suffix] = dict(ref, index=8)
            self.assertEqual(restored_input(options, label), "")
            self.assertEqual(restored_input(options, label, ref), "")
            self.assertEqual(restored_input(options, ["잘못된 설정"]), "")

    def test_cuda_errors(self):
        self.assertIn("GPU 메모리", failure_message(RuntimeError("CUDA failed with error out of memory"), "cuda"))
        self.assertIn("드라이버", failure_message(RuntimeError("CUDA driver version is insufficient"), "cuda"))
        self.assertEqual(failure_message(ValueError("original"), "cpu"), "original")

    def test_backend_failure_leaves_other_inputs_available(self):
        import sounddevice as sd
        speaker = {"backend": "wasapi_loopback", "index": 1, "name": "Speaker", "hostapi": "Windows WASAPI loopback"}
        with patch("capture.loopback.list_devices", return_value=[speaker]), \
                patch("capture.loopback.default_label", return_value=""), \
                patch.object(sd, "query_devices", side_effect=sd.PortAudioError("disconnected")):
            event = devices()
            self.assertEqual(list(event["options"].values()), [speaker])
            self.assertIn("마이크", event["message"])
        with patch("capture.loopback.list_devices", side_effect=OSError("unplugged")), \
                patch.object(sd, "query_devices", return_value=[]), patch.object(sd, "query_hostapis", return_value=[]):
            event = devices()
            self.assertFalse(event["options"])
            self.assertIn("장치를 연결", event["message"])


@unittest.skipUnless(sys.platform == "win32", "Windows model file lock")
class DownloadRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.target = Path(directory) / "model.bin"
        self.part = self.target.with_suffix(".bin.part")
        self.data = b"abcdefghijkl"
        self.entry = {"bytes": len(self.data), "digest": hashlib.sha256(self.data).hexdigest()}

    def response(self, data, status=200, span=None):
        response = io.BytesIO(data)
        response.status = status
        response.headers = {"Content-Range": span}
        return response

    def download(self):
        download_file("https://example.org/model", self.target, self.entry, lambda _: None, lambda: False)

    def test_truncated_request_then_range_retry(self):
        with patch("models.urllib.request.urlopen", side_effect=[
                self.response(self.data[:4]), self.response(self.data[4:], 206, "bytes 4-11/12")]) as fetch:
            with self.assertRaises(OSError):
                self.download()
            self.assertFalse(self.target.exists())
            self.assertEqual(self.part.read_bytes(), self.data[:4])
            self.download()
            self.assertEqual(fetch.call_args.args[0].get_header("Range"), "bytes=4-")
        self.assertEqual(self.target.read_bytes(), self.data)
        self.assertFalse(self.part.exists())

    def test_ignored_range_and_bad_range_restart(self):
        for responses in ([self.response(self.data)], [self.response(b"xx", 206, "bytes 0-1/12"), self.response(self.data)]):
            self.part.write_bytes(b"abc")
            with patch("models.urllib.request.urlopen", side_effect=responses):
                self.download()
            self.assertEqual(self.target.read_bytes(), self.data)
            self.target.unlink()

    def test_hash_size_disk_and_lock_failures_preserve_target(self):
        import msvcrt
        self.target.write_bytes(b"old")
        for data in (b"x"*12, b"x"*13):
            with patch("models.urllib.request.urlopen", return_value=self.response(data)), self.assertRaises(ValueError):
                self.download()
        with patch("models.shutil.disk_usage", return_value=SimpleNamespace(free=0)), \
                patch("models.urllib.request.urlopen") as fetch, self.assertRaisesRegex(OSError, "여유 공간"):
            self.download()
        fetch.assert_not_called()
        with self.target.with_suffix(".bin.lock").open("r+b") as lock:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            with self.assertRaisesRegex(RuntimeError, "다른 창"):
                self.download()
        self.assertEqual(self.target.read_bytes(), b"old")
