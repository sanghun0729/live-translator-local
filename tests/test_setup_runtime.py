"""First-time engine installation in a running private Python process."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import setup_runtime as setup


class FirstInstallTests(unittest.TestCase):
    def test_new_site_directory_is_visible_without_restarting(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            packages = home / "Lib/site-packages"
            lock = home / "requirements.txt"
            lock.write_text("lt-install-probe==1\n", encoding="utf-8")

            def simulate_command(*args, **kwargs):
                info = packages / "lt_install_probe-1.dist-info"
                info.mkdir(parents=True, exist_ok=True)
                (info / "METADATA").write_text("Name: lt-install-probe\nVersion: 1\n", encoding="utf-8")
                process = MagicMock()
                process.__enter__.return_value.wait.return_value = 0
                return process

            with patch.object(sys, "prefix", str(home)), patch.object(sys, "path", list(sys.path)), \
                    patch.object(setup, "BASE", lock), patch.object(setup, "DIST", home/"distribution.json"), \
                    patch.object(setup.sysconfig, "get_path", return_value=str(packages)), \
                    patch.object(setup.subprocess, "Popen", side_effect=simulate_command):
                self.assertFalse(setup.matches(lock))
                setup.install_engine(False, lambda _: None)
                self.assertTrue(setup.matches(lock))

    def test_distribution_matches_immutable_pypi_wheels(self):
        path = Path(__file__).resolve().parents[1] / "engine-windows.json"
        entries = json.loads(path.read_bytes())
        with patch.object(setup, "DIST", path), patch.object(setup, "BASE", path.with_name("engine-lock.txt")), \
                patch.object(setup, "fetch_checked") as fetch:
            setup.download_wheels(path.parent, lambda _: None)
            self.assertEqual(fetch.call_count, len(entries))
            self.assertEqual(len({e["filename"] for e in entries}), len(entries))
            for call in fetch.call_args_list:
                e, target, _ = call.args
                self.assertEqual(target.name, e["filename"])
                self.assertTrue(e["url"].startswith("https://files.pythonhosted.org/"))
                self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")
                self.assertGreater(e["size"], 0)

    def test_bad_wheel_source_or_version_stops_before_network(self):
        path = Path(__file__).resolve().parents[1] / "engine-windows.json"
        with tempfile.TemporaryDirectory() as tmp, patch.object(setup, "BASE", path.with_name("engine-lock.txt")), \
                patch.object(setup, "DIST", Path(tmp) / "manifest"), patch.object(setup, "fetch_checked") as fetch:
            for key, value in (("filename", "../a.whl"), ("version", "99"), ("url", "https://example.com/a.whl")):
                entries = json.loads(path.read_bytes())
                entries[-1][key] = value
                setup.DIST.write_text(json.dumps(entries), encoding="utf-8")
                with self.assertRaises(ValueError):
                    setup.download_wheels(Path(tmp), lambda _: None)
            fetch.assert_not_called()
