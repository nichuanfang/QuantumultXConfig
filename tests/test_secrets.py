import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import main  # noqa: E402
from quantumultx.secrets import (  # noqa: E402
    MITM_P12_KEY,
    SERVER_REMOTE_KEY,
    ReleaseSecrets,
    SecretsError,
)


FIXED_TIME = datetime(2026, 1, 2, 3, 4, 5)


class SecretsTests(unittest.TestCase):
    def test_reads_optional_secrets_from_environment(self):
        secrets = ReleaseSecrets.from_environment(
            {
                SERVER_REMOTE_KEY: "https://example.com/qx.txt, tag=test",
                MITM_P12_KEY: " dGVzdA== ",
                "QX_MITM_HOSTNAME": "*.example.com",
            }
        )

        self.assertEqual(
            secrets.server_remote,
            "https://example.com/qx.txt, tag=test",
        )
        self.assertEqual(secrets.mitm_p12, "dGVzdA==")
        self.assertEqual(secrets.mitm_hostname, "*.example.com")
        self.assertIsNone(secrets.mitm_passphrase)

    def test_required_secrets_fail_before_rendering(self):
        with self.assertRaisesRegex(
            SecretsError,
            "QX_SERVER_REMOTE.*QX_MITM_PASSPHRASE.*QX_MITM_P12",
        ):
            ReleaseSecrets.from_environment({}, required=True)

    def test_rejects_invalid_url_and_multiline_mitm_values(self):
        for environment, message in (
            ({SERVER_REMOTE_KEY: "not-a-url"}, "must start with"),
            ({"QX_MITM_PASSPHRASE": "one\ntwo"}, "single line"),
            ({MITM_P12_KEY: "not base64"}, "valid base64"),
        ):
            with self.subTest(environment=environment):
                with self.assertRaisesRegex(SecretsError, message):
                    ReleaseSecrets.from_environment(environment)

    def test_accepts_wrapped_p12_base64(self):
        secrets = ReleaseSecrets.from_environment(
            {MITM_P12_KEY: "dGVzdC1wMTIt\nYnl0ZXM="}
        )

        self.assertEqual(secrets.mitm_p12, "dGVzdC1wMTItYnl0ZXM=")

    def test_release_command_renders_secrets_before_writing(self):
        environment = {
            "QX_SERVER_REMOTE": (
                "https://example.com/sub?token=hidden, tag=私有机场, "
                "update-interval=86400, opt-parser=true, enabled=true"
            ),
            "QX_MITM_PASSPHRASE": "test-passphrase",
            "QX_MITM_P12": "dGVzdC1wMTItYnl0ZXM=",
            "QX_MITM_HOSTNAME": "*.example.com",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_project(root)
            with mock.patch.dict(os.environ, environment, clear=False):
                main.main(["--release"], project_root=root)

            full = (root / "dist/quantumultx_full.conf").read_text(encoding="utf-8")
            minimal = (root / "dist/quantumultx_minimal.conf").read_text(encoding="utf-8")
            self.assertIn("tag=私有机场", full)
            self.assertIn("passphrase = test-passphrase", full)
            self.assertIn("p12 = dGVzdC1wMTItYnl0ZXM=", full)
            self.assertIn("hostname = *.example.com", full)
            self.assertIn("tag=私有机场", minimal)
            self.assertNotIn("passphrase =", minimal)
            self.assertNotIn("p12 =", minimal)
            self.assertNotIn("__QX_", full)
            self.assertNotIn("__QX_", minimal)

    def test_release_command_fails_before_writing_when_secret_is_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_project(root)
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(SecretsError, "QX_SERVER_REMOTE"):
                    main.main(["--release"], project_root=root)

            self.assertFalse((root / "dist").exists())

    @staticmethod
    def _copy_project(destination):
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT_ROOT / "main.py", destination / "main.py")
        shutil.copytree(PROJECT_ROOT / "quantumultx", destination / "quantumultx")
        shutil.copytree(PROJECT_ROOT / "config", destination / "config")


if __name__ == "__main__":
    unittest.main()
