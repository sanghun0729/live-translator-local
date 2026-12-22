"""Use synthetic archives, no network, device or original project."""

import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from model_manager import approval_text
from radio import components as c
from radio import downloads as dl
from radio.manager import Manager
from radio.public_engine import prompt, review


class Response(io.BytesIO):
    status = 200


class PublicInstall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.enterContext(patch.object(c, "DATA", self.folder))
        self.enterContext(patch.object(c, "STORE", self.folder / "components"))

    def archive(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as bundle:
            bundle.writestr("llama-server.exe", b"demo")
            bundle.writestr("unused.dll", b"not included")
            bundle.writestr("../escape", b"not included")
        data = data.getvalue()
        entry = {
            "name": "llama.cpp-core",
            "url": "https://github.com/example/core.zip",
            "digest": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "extract": {"llama-server.exe": 4},
        }
        gguf = b"ABCD"
        model = {
            "name": c.GGUF,
            "url": "https://huggingface.co/example/" + c.GGUF,
            "digest": hashlib.sha256(gguf).hexdigest(),
            "bytes": 4,
        }
        self.enterContext(patch.dict(dl.CATALOG, core=[entry, model]))
        return data, gguf

    def test_public_install_repair_atomic_failure_and_remove(self):
        archive, gguf = self.archive()

        def install(content):
            with patch("urllib.request.urlopen", side_effect=[Response(content), Response(gguf)]):
                dl.install("core", lambda _: None, lambda: False)

        install(archive)
        root = c.directory("core")
        self.assertFalse(c.enabled())
        self.assertTrue(c.public("core"))
        self.assertTrue(c.ready("core", True))
        self.assertFalse((root / "app").exists())
        self.assertFalse((root / "llama/unused.dll").exists())
        self.assertFalse((root / "escape").exists())
        with self.assertRaises(ValueError):
            install(bytes(len(archive)))
        self.assertTrue(c.ready("core", True))
        (root / "llama/llama-server.exe").unlink()
        self.assertFalse(c.ready("core"))
        with patch("urllib.request.urlopen", return_value=Response(archive)) as fetch:
            dl.install("core", lambda _: None, lambda: False)
            fetch.assert_called_once()
        self.assertTrue(c.ready("core", True))
        c.remove("core")
        self.assertFalse(root.exists())
        install(archive)
        self.assertTrue(c.ready("core", True))

    def test_cancel_before_download_and_cleanup(self):
        with patch("urllib.request.urlopen") as fetch, self.assertRaises(InterruptedError):
            dl.install("cuda", Mock(), lambda: True)
        fetch.assert_not_called()
        self.assertFalse(c.ready("cuda"))
        c.uninstall()
        self.assertFalse((c.STORE / ".download-cuda").exists())

    def test_pocket_rejects_wrong_weights_before_fetch(self):
        wrong = self.folder / "unapproved"
        wrong.write_bytes(b"bad")
        with patch("urllib.request.urlopen") as fetch, self.assertRaises(ValueError):
            dl.install("pocket", Mock(), lambda: False, {"p18.safetensors": wrong})
        fetch.assert_not_called()
        self.assertFalse(c.ready("pocket"))

    def test_user_declines_and_lock(self):
        manager = Manager(Mock(base_ready=True))
        with (
            patch.object(manager, "run") as run,
            patch("radio.manager.messagebox.askyesno", return_value=False) as ask,
        ):
            manager.fetch("core")
            self.assertIn("1,936", ask.call_args.args[1])
            run.assert_not_called()
        with c.operation_lock(), self.assertRaises(RuntimeError), c.operation_lock():
            self.fail("second installer started")

    def test_catalog_and_terms(self):
        hosts = {"github.com", "huggingface.co", "files.pythonhosted.org", "download-r2.pytorch.org"}
        for entries in dl.CATALOG.values():
            for entry in entries:
                uri = urlsplit(entry["url"])
                self.assertIn(uri.netloc, hosts)
                self.assertEqual(uri.scheme, "https")
                self.assertFalse(uri.query)
                self.assertRegex(entry["digest"], r"^[0-9a-f]{64}$")
                self.assertGreater(entry["bytes"], 0)
        self.assertIn("비상업", approval_text({"nllb": {"model.bin": 1}}))

    def test_public_quality_checks(self):
        self.assertIn("Squad 3", prompt("3분대 왼쪽"))
        self.assertFalse(review("3분대 왼쪽", "Squad 3, left."))
        self.assertTrue(review("3분대 왼쪽", "Squad 4, left."))
        self.assertTrue(review("사격 금지", "Fire."))
        self.assertTrue(review("오른쪽", "Left."))
