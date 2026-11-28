import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import main  # noqa: E402
from quantumultx.manifest import ManifestError, load_profiles  # noqa: E402
from quantumultx.release import build_release_plan, write_release_plan  # noqa: E402
from quantumultx.rendering import validate_profile  # noqa: E402


FIXED_TIME = datetime(2026, 1, 2, 3, 4, 5)


class ManifestTests(unittest.TestCase):
    def test_manifest_preserves_profile_order_and_gist_targets(self):
        definitions = load_profiles(PROJECT_ROOT)

        self.assertEqual(
            [
                (definition.id, definition.gist_file, definition.gist_secret)
                for definition in definitions
            ],
            [
                ("full", "qx.conf", "QX_GIST_ID"),
                ("minimal", "qx.minimal.conf", "QX_GIST_ID"),
            ],
        )
        self.assertEqual(
            definitions[0].output_relative_path,
            Path("dist/quantumultx_full.conf"),
        )

    def test_release_plan_covers_both_files_in_the_existing_gist(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_project(root)
            main.write_profiles(root, main.render_profiles(root, FIXED_TIME))

            plan = build_release_plan(root)

            self.assertEqual(plan["version"], 1)
            self.assertEqual(
                plan["items"],
                [
                    {
                        "id": "full",
                        "path": "dist/quantumultx_full.conf",
                        "gist_file": "qx.conf",
                        "gist_secret": "QX_GIST_ID",
                    },
                    {
                        "id": "minimal",
                        "path": "dist/quantumultx_minimal.conf",
                        "gist_file": "qx.minimal.conf",
                        "gist_secret": "QX_GIST_ID",
                    },
                ],
            )

    def test_new_profile_is_rendered_without_python_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_project(root)
            (root / "config/profiles/minimal_extra.conf").write_text(
                "{general}\n{dns}\n{policy}\n{server_local}\n{server_remote}\n"
                "{filter_local}\n{filter_remote}\n{rewrite_local}\n"
                "{rewrite_remote.minimal}\n{task_local.minimal}\n"
                "{http_backend}\n{mitm.minimal}\n",
                encoding="utf-8",
            )
            manifest = root / "config/profiles.toml"
            manifest.write_text(
                manifest.read_text(encoding="utf-8")
                + '\n[[profiles]]\nid = "minimal_extra"\n'
                'template = "config/profiles/minimal_extra.conf"\n',
                encoding="utf-8",
            )

            profiles = main.render_profiles(root, FIXED_TIME)

            self.assertIn("quantumultx_minimal_extra.conf", profiles)

    def test_manifest_rejects_unknown_fields_and_invalid_names(self):
        cases = {
            "field": '\n[[profiles]]\nid = "extra"\ntemplate = "config/profiles/full.conf"\nunknown = "x"\n',
            "filename": '\n[[profiles]]\nid = "extra"\ntemplate = "config/profiles/full.conf"\ngist_file = "x.txt"\ngist_secret = "X_GIST_ID"\n',
            "together": '\n[[profiles]]\nid = "extra"\ntemplate = "config/profiles/full.conf"\ngist_file = "x.conf"\n',
            "escape": '\n[[profiles]]\nid = "extra"\ntemplate = "../outside.conf"\n',
        }
        for label, addition in cases.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir) / "project"
                self._copy_project(root)
                manifest = root / "config/profiles.toml"
                manifest.write_text(
                    manifest.read_text(encoding="utf-8") + addition,
                    encoding="utf-8",
                )
                with self.assertRaises(ManifestError):
                    load_profiles(root)

    def test_release_requires_every_artifact_before_writing_plan(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "project"
            self._copy_project(root)
            main.write_profiles(root, main.render_profiles(root, FIXED_TIME))
            (root / "dist/quantumultx_minimal.conf").unlink()

            with self.assertRaisesRegex(FileNotFoundError, "quantumultx_minimal.conf"):
                build_release_plan(root)
            self.assertFalse((root / "dist/release-plan.json").exists())

    def test_release_plan_is_utf8_and_atomic(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            plan = {"version": 1, "items": [{"id": "精简", "path": "x.conf"}]}
            destination = write_release_plan(root, plan)

            self.assertEqual(json.loads(destination.read_text(encoding="utf-8")), plan)
            self.assertEqual(list(destination.parent.glob(".release-plan.json.*")), [])

    def test_validator_rejects_invalid_subscription_and_missing_final(self):
        profiles = main.render_profiles(PROJECT_ROOT, FIXED_TIME)
        full = profiles["quantumultx_full.conf"]

        with self.assertRaisesRegex(ValueError, r"invalid \[server_remote\]"):
            validate_profile(
                full.replace(
                    "[server_remote]\n",
                    "[server_remote]\nnot-a-url, tag=test\n",
                    1,
                ),
                "bad.conf",
                expected_variant="full",
            )
        with self.assertRaisesRegex(ValueError, "final rule"):
            validate_profile(
                full.replace("final, FINAL\n", "", 1),
                "bad.conf",
                expected_variant="full",
            )

    @staticmethod
    def _copy_project(destination):
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT_ROOT / "main.py", destination / "main.py")
        shutil.copytree(PROJECT_ROOT / "quantumultx", destination / "quantumultx")
        shutil.copytree(PROJECT_ROOT / "config", destination / "config")


if __name__ == "__main__":
    unittest.main()
