import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import main  # noqa: E402
from quantumultx.manifest import ManifestError, load_profiles  # noqa: E402
from quantumultx.rendering import (  # noqa: E402
    SECTION_ORDER,
    is_active_line,
    parse_sections,
)
from quantumultx.secrets import ReleaseSecrets  # noqa: E402


FIXED_TIME = datetime(2026, 1, 2, 3, 4, 5)


class GeneratorTests(unittest.TestCase):
    def test_renders_both_profiles_in_section_order(self):
        profiles = main.render_profiles(PROJECT_ROOT, FIXED_TIME)

        self.assertEqual(
            set(profiles),
            {"quantumultx_full.conf", "quantumultx_minimal.conf"},
        )
        for name, content in profiles.items():
            with self.subTest(profile=name):
                self.assertIn("# Quantumult X: 2026-01-02 03:04:05", content)
                self.assertTrue(content.endswith("\n"))
                self.assertNotIn("\r", content)
                self.assertEqual(list(parse_sections(content, name)), list(SECTION_ORDER))

    def test_local_profiles_do_not_embed_credentials(self):
        profiles = main.render_profiles(PROJECT_ROOT, FIXED_TIME)

        for name, content in profiles.items():
            with self.subTest(profile=name):
                sections = parse_sections(content, name)
                self.assertFalse(
                    [line for line in sections["server_remote"] if is_active_line(line)]
                )
                self.assertFalse(
                    [line for line in sections["mitm"] if is_active_line(line)]
                )

    def test_release_secrets_are_injected_only_for_publication(self):
        secrets = ReleaseSecrets(
            server_remote=(
                "https://example.com/sub?token=hidden, tag=私有机场, "
                "update-interval=86400, opt-parser=true, enabled=true"
            ),
            mitm_passphrase="test-passphrase",
            mitm_p12="dGVzdC1wMTItYnl0ZXM=",
            mitm_hostname="*.example.com",
        )
        profiles = main.render_profiles(PROJECT_ROOT, FIXED_TIME, secrets=secrets)

        full = parse_sections(profiles["quantumultx_full.conf"], "full")
        self.assertEqual(
            full["server_remote"].count(
                "https://example.com/sub?token=hidden, tag=私有机场, "
                "update-interval=86400, opt-parser=true, enabled=true"
            ),
            1,
        )
        self.assertIn("passphrase = test-passphrase", full["mitm"])
        self.assertIn("p12 = dGVzdC1wMTItYnl0ZXM=", full["mitm"])
        self.assertIn("hostname = *.example.com", full["mitm"])

        minimal = parse_sections(profiles["quantumultx_minimal.conf"], "minimal")
        self.assertTrue(any("example.com/sub" in line for line in minimal["server_remote"]))
        self.assertFalse(any(is_active_line(line) for line in minimal["mitm"]))

    def test_full_and_minimal_only_differ_in_script_sections(self):
        profiles = main.render_profiles(PROJECT_ROOT, FIXED_TIME)
        full = parse_sections(profiles["quantumultx_full.conf"], "full")
        minimal = parse_sections(profiles["quantumultx_minimal.conf"], "minimal")

        for section in SECTION_ORDER:
            if section in {"rewrite_remote", "task_local", "mitm"}:
                continue
            with self.subTest(section=section):
                self.assertEqual(full[section], minimal[section])

        self.assertTrue(
            any(is_active_line(line) for line in full["rewrite_remote"])
        )
        self.assertFalse(
            any(is_active_line(line) for line in minimal["rewrite_remote"])
        )
        self.assertFalse(any(is_active_line(line) for line in minimal["task_local"]))
        self.assertFalse(any(is_active_line(line) for line in minimal["mitm"]))

    def test_full_keeps_youtube_rewrite_and_minimal_disables_it(self):
        profiles = main.render_profiles(PROJECT_ROOT, FIXED_TIME)
        marker = "YouTubeAds-PiP-BackgroundPlay/main/YouTubeAds.conf"

        full_lines = profiles["quantumultx_full.conf"].splitlines()
        minimal_lines = profiles["quantumultx_minimal.conf"].splitlines()
        self.assertTrue(
            any(marker in line and is_active_line(line) for line in full_lines)
        )
        self.assertFalse(
            any(marker in line and is_active_line(line) for line in minimal_lines)
        )
        self.assertTrue(any(marker in line for line in minimal_lines))

    def test_profiles_preserve_key_network_settings_and_rules(self):
        profiles = main.render_profiles(PROJECT_ROOT, FIXED_TIME)
        for name, content in profiles.items():
            with self.subTest(profile=name):
                for expected in (
                    "server_check_url = http://cp.cloudflare.com/generate_204",
                    "url-latency-benchmark=自动选择",
                    "static=人工智能, AI 优选, US, JP, SG, TW, 选择节点, proxy",
                    "host-suffix, nas.chuanfang.org, direct",
                    "force-policy=人工智能",
                    "force-policy=国外影视",
                    "GEOIP, CN, DIRECT",
                    "final, FINAL",
                ):
                    self.assertIn(expected, content)

    def test_unknown_policy_is_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_build_inputs(root)
            rule = root / "config/sections/filter_local.conf"
            rule.write_text(
                rule.read_text(encoding="utf-8").replace(
                    "host-suffix, chuanfang.org, direct",
                    "host-suffix, chuanfang.org, MissingPolicy",
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "MissingPolicy"):
                main.render_profiles(root, FIXED_TIME)

    def test_invalid_profile_writes_nothing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_build_inputs(root)
            dist = root / "dist"
            dist.mkdir()
            sentinel = dist / "do-not-replace.txt"
            sentinel.write_text("existing output", encoding="utf-8")

            profiles = main.render_profiles(root, FIXED_TIME)
            profiles["quantumultx_full.conf"] = profiles[
                "quantumultx_full.conf"
            ].replace("[mitm]", "[InvalidSection]", 1)
            with self.assertRaisesRegex(ValueError, "InvalidSection"):
                main.write_profiles(root, profiles)

            self.assertEqual(sentinel.read_text(encoding="utf-8"), "existing output")
            self.assertEqual(list(dist.glob("quantumultx_*.conf")), [])

    def test_script_uses_project_root_when_run_from_outside_repository(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            root = temp_root / "project"
            outside = temp_root / "outside"
            outside.mkdir()
            self._copy_build_inputs(root)

            result = subprocess.run(
                [sys.executable, str(root / "main.py")],
                cwd=str(outside),
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertEqual(len(list((root / "dist").glob("quantumultx_*.conf"))), 2)

    def test_manifest_rejects_duplicate_gist_filenames(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_build_inputs(root)
            manifest = root / "config/profiles.toml"
            manifest.write_text(
                manifest.read_text(encoding="utf-8").replace(
                    'gist_file = "qx.minimal.conf"',
                    'gist_file = "qx.conf"',
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ManifestError, "Duplicate gist_file"):
                load_profiles(root)

    @staticmethod
    def _copy_build_inputs(destination):
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT_ROOT / "main.py", destination / "main.py")
        shutil.copytree(PROJECT_ROOT / "quantumultx", destination / "quantumultx")
        shutil.copytree(PROJECT_ROOT / "config", destination / "config")


if __name__ == "__main__":
    unittest.main()
