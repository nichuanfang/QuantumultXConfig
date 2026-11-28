"""Render Quantumult X profiles from section fragments."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Mapping

from quantumultx.manifest import load_profiles
from quantumultx.secrets import ReleaseSecrets


PLACEHOLDER_PATTERN = re.compile(r"\{([a-z0-9_.-]+)\}")
SECRET_PLACEHOLDER_PATTERN = re.compile(r"^# __QX_([A-Z0-9_]+)__$")
SECTION_PATTERN = re.compile(r"^\s*\[([^\]]+)\]\s*$")
GENERATED_HEADER_PATTERN = re.compile(
    r"^# Quantumult X: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\n"
)
SECTIONS_DIRECTORY = Path("config/sections")
PREAMBLE_PATH = Path("config/preamble.conf")
SECTION_ORDER = (
    "general",
    "dns",
    "policy",
    "server_local",
    "server_remote",
    "filter_local",
    "filter_remote",
    "rewrite_local",
    "rewrite_remote",
    "task_local",
    "http_backend",
    "mitm",
)


def read_file(file_path: Path) -> str:
    """Read a UTF-8 project input file with normalized line endings."""
    return file_path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")


def load_section_fragments(project_root: Path) -> dict[str, str]:
    """Load every section fragment using its filename as the placeholder name."""
    project_root = Path(project_root).resolve()
    fragments = {}
    for path in sorted((project_root / SECTIONS_DIRECTORY).glob("*.conf")):
        name = path.stem
        if name in fragments:
            raise ValueError(
                "Duplicate section fragment name {!r}; filenames must be unique".format(name)
            )
        fragments[name] = read_file(path)
    if not fragments:
        raise FileNotFoundError(
            "No section fragments found in {}".format(project_root / SECTIONS_DIRECTORY)
        )
    return fragments


def resolve_template(template: str, replacements: Mapping[str, str], source: Path) -> str:
    """Resolve placeholders and reject unknown or unresolved names."""
    placeholders = set(PLACEHOLDER_PATTERN.findall(template))
    unknown = placeholders.difference(replacements)
    if unknown:
        names = ", ".join("{" + name + "}" for name in sorted(unknown))
        raise ValueError("Unknown placeholder(s) in {}: {}".format(source, names))

    rendered = PLACEHOLDER_PATTERN.sub(
        lambda match: replacements[match.group(1)], template
    )
    unresolved = PLACEHOLDER_PATTERN.findall(rendered)
    if unresolved:
        names = ", ".join("{" + name + "}" for name in sorted(set(unresolved)))
        raise ValueError("Unresolved placeholder(s) in {}: {}".format(source, names))
    return rendered


def parse_sections(content: str, source: str) -> dict[str, list[str]]:
    """Parse a QX document into its section bodies and validate the header."""
    sections: dict[str, list[str]] = {}
    current = None
    for line in content.splitlines():
        match = SECTION_PATTERN.match(line)
        if match:
            current = match.group(1).strip()
            if current in sections:
                raise ValueError(
                    "{} contains duplicate [{}] sections".format(source, current)
                )
            sections[current] = []
            continue
        if current is not None:
            sections[current].append(line)
    return sections


def is_active_line(line: str) -> bool:
    """Return whether a QX line is executable rather than a comment or blank."""
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith(("#", ";", "//"))


def validate_profile(
    content: str,
    source: str,
    *,
    expected_variant: str,
    check_placeholders: bool = True,
    check_secrets: bool = True,
) -> None:
    """Reject malformed or inconsistent generated profiles before writing."""
    if check_placeholders and PLACEHOLDER_PATTERN.search(content):
        raise ValueError("Unresolved placeholder in generated profile {}".format(source))
    if check_secrets and SECRET_PLACEHOLDER_PATTERN.search(content):
        raise ValueError("Unresolved secret placeholder in {}".format(source))
    if not content.endswith("\n"):
        raise ValueError("{} must end with a newline".format(source))
    if "\r" in content:
        raise ValueError("{} must use LF line endings".format(source))
    if expected_variant not in {"full", "minimal"}:
        raise ValueError("Unknown expected profile variant: {}".format(expected_variant))

    sections = parse_sections(content, source)
    found = list(sections)
    if found != list(SECTION_ORDER):
        raise ValueError(
            "{} must contain exactly these sections in order: {}; found {}".format(
                source, ", ".join(SECTION_ORDER), ", ".join(found)
            )
        )
    if sections["general"] == []:
        raise ValueError("{} has an empty [general] section".format(source))
    if not any(is_active_line(line) for line in sections["policy"]):
        raise ValueError("{} has no active [policy] entries".format(source))
    if not any(
        line.strip().lower().startswith("final,")
        for line in sections["filter_local"]
    ):
        raise ValueError("{} must end [filter_local] with a final rule".format(source))

    active_server_remote = [
        line for line in sections["server_remote"] if is_active_line(line)
    ]
    for line in active_server_remote:
        if not line.lower().startswith(("http://", "https://")):
            raise ValueError(
                "{} has an invalid [server_remote] entry: {}".format(source, line)
            )

    policy_names = _policy_names(sections["policy"])
    unknown_policies = []
    for line in sections["filter_local"]:
        if is_active_line(line):
            parts = [part.strip() for part in line.split(",")]
            if len(parts) >= 3 and parts[0].lower() not in {"final"}:
                policy = parts[2]
                if (
                    policy.lower() not in {"direct", "proxy", "reject"}
                    and policy not in policy_names
                ):
                    unknown_policies.append(policy)
    for line in sections["filter_remote"]:
        if not is_active_line(line):
            continue
        force_policy = _option(line, "force-policy")
        if (
            force_policy
            and force_policy.lower() not in {"direct", "proxy", "reject"}
            and force_policy not in policy_names
        ):
            unknown_policies.append(force_policy)
    if unknown_policies:
        raise ValueError(
            "{} references unknown policy name(s): {}".format(
                source, ", ".join(sorted(set(unknown_policies)))
            )
        )

    active_rewrites = [
        line for line in sections["rewrite_remote"] if is_active_line(line)
    ]
    active_tasks = [line for line in sections["task_local"] if is_active_line(line)]
    active_mitm = [line for line in sections["mitm"] if is_active_line(line)]
    if expected_variant == "minimal":
        if active_rewrites or active_tasks or active_mitm:
            raise ValueError(
                "{} must not contain active rewrites, tasks or MITM hostnames".format(
                    source
                )
            )
    else:
        if not active_rewrites:
            raise ValueError("{} must contain an active rewrite resource".format(source))


def _policy_names(lines: list[str]) -> set[str]:
    names = set()
    for line in lines:
        if not is_active_line(line):
            continue
        definition = line.split("=", 1)
        if len(definition) == 2:
            names.add(definition[1].split(",", 1)[0].strip())
    return names


def _option(line: str, key: str) -> str | None:
    for part in line.split(",")[1:]:
        field = part.strip()
        if field.startswith(key + "="):
            return field.split("=", 1)[1].strip()
    return None


def render_profiles(
    project_root: Path,
    generated_at: datetime | None = None,
    *,
    secrets: ReleaseSecrets | None = None,
) -> dict[str, str]:
    """Render and validate every generated profile without writing files."""
    project_root = Path(project_root).resolve()
    definitions = load_profiles(project_root)
    fragments = load_section_fragments(project_root)
    preamble = read_file(project_root / PREAMBLE_PATH).rstrip("\n")
    timestamp = generated_at or datetime.now()
    header = timestamp.strftime("# Quantumult X: %Y-%m-%d %H:%M:%S")

    profiles = {}
    for definition in definitions:
        template_path = project_root / definition.template
        body = resolve_template(read_file(template_path), fragments, template_path)
        body = apply_secret_placeholders(
            body,
            source=template_path,
            variant=profile_variant(definition.template),
            secrets=secrets or ReleaseSecrets(),
        )
        body = re.sub(r"\n{3,}", "\n\n", body)
        content = "\n".join((header, preamble, "", body.rstrip("\n"), ""))
        validate_profile(
            content,
            definition.output_filename,
            expected_variant=profile_variant(definition.template),
            check_secrets=secrets is None,
        )
        profiles[definition.output_filename] = content

    return profiles


def profile_variant(template: PurePosixPath | str) -> str:
    """Infer the validation variant from the template filename convention."""
    stem = Path(str(template)).stem
    return "minimal" if stem.startswith("minimal") else "full"


def apply_secret_placeholders(
    body: str,
    *,
    source: Path,
    variant: str,
    secrets: ReleaseSecrets,
) -> str:
    """Replace secret placeholders with values or clearly marked omitted lines."""
    values = {
        "SERVER_REMOTE": secrets.server_remote,
        "MITM_PASSPHRASE": secrets.mitm_passphrase,
        "MITM_P12": secrets.mitm_p12,
        "MITM_HOSTNAME": secrets.mitm_hostname,
    }
    found = set()

    def replace(line_match: re.Match[str]) -> str:
        name = line_match.group(1)
        found.add(name)
        value = values.get(name)
        if name == "MITM_HOSTNAME":
            if not value:
                return "# hostname is not configured"
            return "hostname = {}".format(value)
        if name == "SERVER_REMOTE":
            if not value:
                return "# server subscription is not configured"
            return value
        if name == "MITM_PASSPHRASE":
            if not value:
                return "# passphrase is not configured"
            return "passphrase = {}".format(value)
        if name == "MITM_P12":
            if not value:
                return "# p12 is not configured"
            return "p12 = {}".format(value)
        raise ValueError(
            "Unknown secret placeholder {{__QX_{}__}} in {}".format(name, source)
        )

    rendered = re.sub(
        r"(?m)^# __QX_([A-Z0-9_]+)__$",
        replace,
        body,
    )

    if variant == "minimal" and found.intersection(
        {"MITM_PASSPHRASE", "MITM_P12", "MITM_HOSTNAME"}
    ):
        raise ValueError(
            "Minimal profile {} must not define MITM secrets".format(source)
        )
    return rendered


def without_generated_header(content: str) -> str:
    """Remove only the timestamped header used to identify generated profiles."""
    return GENERATED_HEADER_PATTERN.sub("", content, count=1)
