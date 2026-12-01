import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from updates import FILENAME, REPO, fetch_checked, parse_release, stage_launcher


class UpdateTests(unittest.TestCase):
    def release(self):
        return {"tag_name":"v0.10.0","body":"자막 변경 내용","assets":[{
            "name":FILENAME, "browser_download_url":f"https://github.com/{REPO}/releases/download/v0.10.0/{FILENAME}",
            "state":"uploaded", "size":4, "digest":"sha256:"+hashlib.sha256(b"test").hexdigest()}]}

    def test_stable_semver_and_notes(self):
        release = self.release()
        self.assertEqual(parse_release(release,"0.9.1")["notes"],release["body"])
        self.assertIsNone(parse_release(release,"0.10.0"))
        self.assertIsNone(parse_release(release,"0.11.0"))
        for flag in ("draft","prerelease"):
            self.assertIsNone(parse_release(dict(release, **{flag:True}),"0.9.1"))

    def test_asset_requires_expected_url_and_hash(self):
        for key, invalid in (("digest",""), ("browser_download_url","https://example.org/file")):
            data = self.release()
            data["assets"][0][key] = invalid
            with self.assertRaises(ValueError):
                parse_release(data,"0.2.0")

    def test_corrupt_response_preserves_installed_and_staged_exes(self):
        release = parse_release(self.release(),"0.2.0")
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ",LOCALAPPDATA=tmp):
            source = Path(tmp)/"download"
            source.write_bytes(b"test")
            release["url"] = source.as_uri()
            target = stage_launcher(release,lambda _:None)
            self.assertEqual(target.read_bytes(),b"test")
            for contents in (b"bad!",b"t",b"too long"):
                source.write_bytes(contents)
                with self.assertRaises(ValueError):
                    stage_launcher(release,lambda _:None)
                self.assertEqual(target.read_bytes(),b"test")
                self.assertEqual(list(target.parent.iterdir()),[target])
