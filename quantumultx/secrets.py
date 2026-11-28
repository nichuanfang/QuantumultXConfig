"""Load and validate secrets injected only into published profiles."""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from typing import Mapping


SERVER_REMOTE_KEY = "QX_SERVER_REMOTE"
MITM_PASSPHRASE_KEY = "QX_MITM_PASSPHRASE"
MITM_P12_KEY = "QX_MITM_P12"
MITM_HOSTNAME_KEY = "QX_MITM_HOSTNAME"
REQUIRED_RELEASE_KEYS = (
    SERVER_REMOTE_KEY,
    MITM_PASSPHRASE_KEY,
    MITM_P12_KEY,
)
WHITESPACE_PATTERN = re.compile(r"\s+")


class SecretsError(ValueError):
    """Raised when release secrets are missing or malformed."""


@dataclass(frozen=True)
class ReleaseSecrets:
    """Optional credentials rendered into profiles at release time."""

    server_remote: str | None = None
    mitm_passphrase: str | None = None
    mitm_p12: str | None = None
    mitm_hostname: str | None = None

    @classmethod
    def from_environment(
        cls,
        environment: Mapping[str, str],
        *,
        required: bool = False,
    ) -> "ReleaseSecrets":
        """Read known secret names, validating any values that are present."""
        raw_server = environment.get(SERVER_REMOTE_KEY, "")
        raw_passphrase = environment.get(MITM_PASSPHRASE_KEY, "")
        raw_p12 = environment.get(MITM_P12_KEY, "")
        raw_hostname = environment.get(MITM_HOSTNAME_KEY, "")

        if required:
            missing = [
                name
                for name, value in (
                    (SERVER_REMOTE_KEY, raw_server),
                    (MITM_PASSPHRASE_KEY, raw_passphrase),
                    (MITM_P12_KEY, raw_p12),
                )
                if not value.strip()
            ]
            if missing:
                raise SecretsError(
                    "Missing required GitHub Actions secret(s): {}".format(
                        ", ".join(missing)
                    )
                )

        return cls(
            server_remote=_normalize_server_remote(raw_server),
            mitm_passphrase=_normalize_single_line(
                raw_passphrase, MITM_PASSPHRASE_KEY
            ),
            mitm_p12=_normalize_p12(raw_p12),
            mitm_hostname=_normalize_single_line(
                raw_hostname, MITM_HOSTNAME_KEY
            ),
        )


def _normalize_server_remote(value: str) -> str | None:
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None

    lines = []
    for index, line in enumerate(text.split("\n"), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.lower().startswith(("http://", "https://")):
            raise SecretsError(
                "{} line {} must start with http:// or https://".format(
                    SERVER_REMOTE_KEY, index
                )
            )
        if "[" in stripped or "]" in stripped:
            raise SecretsError(
                "{} line {} must not contain section brackets".format(
                    SERVER_REMOTE_KEY, index
                )
            )
        lines.append(stripped)
    return "\n".join(lines) or None


def _normalize_single_line(value: str, name: str) -> str | None:
    stripped = value.strip()
    if not stripped:
        return None
    if "\n" in stripped or "\r" in stripped:
        raise SecretsError("{} must be a single line".format(name))
    return stripped


def _normalize_p12(value: str) -> str | None:
    compact = WHITESPACE_PATTERN.sub("", value)
    if not compact:
        return None
    if len(compact) % 4:
        raise SecretsError("{} must be valid base64".format(MITM_P12_KEY))
    try:
        decoded = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as error:
        raise SecretsError(
            "{} must be valid base64".format(MITM_P12_KEY)
        ) from error
    if not decoded:
        raise SecretsError("{} must not decode to empty data".format(MITM_P12_KEY))
    return compact
