"""First-time engine installation in a running private Python process."""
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
