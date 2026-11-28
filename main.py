"""Build Quantumult X profiles and optionally prepare their Gist release."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Mapping, Sequence

if sys.version_info < (3, 11):
    raise RuntimeError("QuantumultXConfig requires Python 3.11 or newer")

from quantumultx.manifest import load_profiles
from quantumultx.release import build_release_plan, write_release_plan
from quantumultx.rendering import (
    profile_variant,
    render_profiles as _render_profiles,
    validate_profile,
)
from quantumultx.secrets import ReleaseSecrets
from quantumultx.storage import write_profiles as _write_profiles


PROJECT_ROOT = Path(__file__).resolve().parent


def render_profiles(
    project_root: Path = PROJECT_ROOT,
    generated_at: datetime | None = None,
    *,
    secrets: ReleaseSecrets | None = None,
) -> dict[str, str]:
    """Render and validate every generated profile without writing files."""
    return _render_profiles(project_root, generated_at, secrets=secrets)


def write_profiles(project_root: Path, profiles: Mapping[str, str]) -> None:
    """Validate all rendered profiles, then atomically replace their destinations."""
    definitions = {
        definition.output_filename: definition.template
        for definition in load_profiles(project_root)
    }
    for filename, content in profiles.items():
        template = definitions.get(filename)
        if template is None:
            raise ValueError("Unexpected generated profile: {}".format(filename))
        validate_profile(
            content,
            filename,
            expected_variant=profile_variant(template),
        )
    _write_profiles(project_root, profiles)


def main(
    argv: Sequence[str] | None = None,
    project_root: Path = PROJECT_ROOT,
) -> None:
    """Build all supported profiles and optionally prepare the release plan."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--release",
        action="store_true",
        help="validate release artifacts and write dist/release-plan.json",
    )
    args = parser.parse_args(argv)

    if args.release:
        secrets = ReleaseSecrets.from_environment(os.environ, required=True)
        profiles = render_profiles(project_root, secrets=secrets)
    else:
        profiles = render_profiles(project_root)
    write_profiles(project_root, profiles)
    if not args.release:
        return

    expected_outputs = {
        definition.output_filename for definition in load_profiles(project_root)
    }
    unexpected_outputs = set(profiles).difference(expected_outputs)
    if unexpected_outputs:
        raise ValueError(
            "Unexpected generated profile(s): {}".format(
                ", ".join(sorted(unexpected_outputs))
            )
        )
    write_release_plan(project_root, build_release_plan(project_root))


if __name__ == "__main__":
    main()
