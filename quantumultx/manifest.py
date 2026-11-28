"""Load and validate the profile manifest."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any


MANIFEST_RELATIVE_PATH = Path("config/profiles.toml")
PROFILE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")
SECRET_NAME_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*$")
GIST_FILE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.conf$")
PROFILE_FIELDS = frozenset({"id", "template", "gist_file", "gist_secret"})


class ManifestError(ValueError):
    """Raised when the profile manifest is incomplete or inconsistent."""


@dataclass(frozen=True)
class ProfileDefinition:
    """One generated profile and its optional Gist target."""

    id: str
    template: PurePosixPath
    gist_file: str | None
    gist_secret: str | None

    @property
    def output_filename(self) -> str:
        return "quantumultx_{}.conf".format(self.id)

    @property
    def output_relative_path(self) -> Path:
        return Path("dist") / self.output_filename


def load_profiles(project_root: Path) -> list[ProfileDefinition]:
    """Load and validate the manifest against a project checkout."""
    project_root = Path(project_root).resolve()
    manifest_path = project_root / MANIFEST_RELATIVE_PATH
    try:
        data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise FileNotFoundError("Profile manifest not found: {}".format(manifest_path)) from None

    unknown_root_fields = set(data).difference({"profiles"})
    if unknown_root_fields:
        raise ManifestError(
            "Unknown field(s) in {}: {}".format(
                manifest_path, _format_names(unknown_root_fields)
            )
        )

    raw_profiles = data.get("profiles")
    if not isinstance(raw_profiles, list) or not raw_profiles:
        raise ManifestError(
            "{} must define a non-empty [[profiles]] list".format(manifest_path)
        )

    profiles = []
    seen_ids = set()
    seen_gist_files = set()
    for index, raw_profile in enumerate(raw_profiles, start=1):
        if not isinstance(raw_profile, dict):
            raise ManifestError("Profile entry {} must be a table".format(index))

        unknown_fields = set(raw_profile).difference(PROFILE_FIELDS)
        if unknown_fields:
            raise ManifestError(
                "Unknown field(s) in profile entry {} of {}: {}".format(
                    index, manifest_path, _format_names(unknown_fields)
                )
            )

        profile_id = raw_profile.get("id")
        if not isinstance(profile_id, str) or not PROFILE_ID_PATTERN.fullmatch(profile_id):
            raise ManifestError(
                "Profile entry {} has an invalid id; use lowercase letters, digits, '_' or '-'".format(
                    index
                )
            )
        if profile_id in seen_ids:
            raise ManifestError(
                "Duplicate profile id in {}: {}".format(manifest_path, profile_id)
            )
        seen_ids.add(profile_id)

        template = _relative_template(raw_profile, project_root, manifest_path)

        gist_file = raw_profile.get("gist_file")
        if gist_file is not None:
            if not isinstance(gist_file, str) or not GIST_FILE_PATTERN.fullmatch(gist_file):
                raise ManifestError(
                    "Profile {!r} has an invalid gist_file; use a .conf filename".format(
                        profile_id
                    )
                )
            if gist_file in seen_gist_files:
                raise ManifestError(
                    "Duplicate gist_file in {}: {}".format(manifest_path, gist_file)
                )
            seen_gist_files.add(gist_file)

        gist_secret = raw_profile.get("gist_secret")
        if gist_secret is not None:
            if not isinstance(gist_secret, str) or not SECRET_NAME_PATTERN.fullmatch(
                gist_secret
            ):
                raise ManifestError(
                    "Profile {!r} has an invalid gist_secret; use an uppercase environment name".format(
                        profile_id
                    )
                )
        if (gist_file is None) != (gist_secret is None):
            raise ManifestError(
                "Profile {!r} must define gist_file and gist_secret together".format(
                    profile_id
                )
            )

        profiles.append(
            ProfileDefinition(
                id=profile_id,
                template=template,
                gist_file=gist_file,
                gist_secret=gist_secret,
            )
        )

    return profiles


def _relative_template(
    profile: dict[str, Any],
    project_root: Path,
    manifest_path: Path,
) -> PurePosixPath:
    value = profile.get("template")
    if not isinstance(value, str) or not value:
        raise ManifestError("Profile field 'template' must be a non-empty path")

    relative_path = PurePosixPath(value)
    if relative_path.is_absolute() or ".." in relative_path.parts:
        raise ManifestError(
            "Profile field 'template' must stay inside the project: {}".format(value)
        )
    if relative_path.parent != PurePosixPath("config/profiles"):
        raise ManifestError(
            "Profile 'template' must be directly under config/profiles: {}".format(value)
        )
    if relative_path.suffix != ".conf":
        raise ManifestError(
            "Profile field 'template' must point to a .conf file: {}".format(value)
        )

    absolute_path = (project_root / relative_path).resolve()
    try:
        absolute_path.relative_to(project_root)
    except ValueError:
        raise ManifestError(
            "Profile field 'template' escapes the project: {}".format(value)
        ) from None
    if not absolute_path.is_file():
        raise FileNotFoundError(
            "Profile template referenced by {} does not exist: {}".format(
                manifest_path, absolute_path
            )
        )
    return relative_path


def _format_names(names: set[str]) -> str:
    return ", ".join(sorted(names))
