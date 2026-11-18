"""Deployment profiles and their fail-closed rules (tourism product T7, D-046 Proposed; D-Q7, D-Q34, D-Q37,
D-Q42, D-Q44 and D-Q45 OPEN).

Restricted engineering only: nothing here deploys, binds a public address or activates a provider. Four
profiles, chosen by ``EYE_OF_RA_ENVIRONMENT``:

- ``development`` (the default) and ``test``: what the repository does today. The partner portal's
  development identity may run, on the loopback interface only.
- ``staging``: a deployment *simulation* on this machine. The production rules apply, but there is no public
  host: the service answers its loopback names only, so no real user can reach it.
- ``production``: the rules a deployment behind a TLS-terminating reverse proxy on the same host must meet.
  The service still listens on the loopback interface only (D-038); the proxy forwards the requests of one
  public host name, which must be named here.

**No fallback.** A strict profile (staging or production) never runs the development identity: with no
reviewed production identity (D-Q34, D-Q42 OPEN), the partner portal, and with it the guest guides, stay off.
Every problem is reported at once and the command refuses to run; nothing is relaxed to make a start succeed.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


STRICT_ENVIRONMENTS: Final = frozenset({Environment.STAGING, Environment.PRODUCTION})
"""Profiles under the production rules: no development identity, no debug logging, models offline."""

HSTS_VALUE: Final = "max-age=31536000"
"""``Strict-Transport-Security`` in production only, where the public origin is HTTPS through the proxy: one
year, without ``includeSubDomains`` or ``preload`` (both bind names this service does not own; an owner
decision with the domain, D-Q44)."""

MAX_HOST_CHARS: Final = 253
MIN_HOST_LABELS: Final = 2
_LABEL: Final = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)")
_TOP_LABEL: Final = re.compile(r"[a-z]{2,63}|xn--[a-z0-9-]{1,59}")
_RESERVED_SUFFIXES: Final = (
    ".localhost",
    ".local",
    ".localdomain",
    ".internal",
    ".invalid",
    ".test",
    ".arpa",
    ".onion",
    ".alt",
    ".lan",
    ".home",
    ".corp",
    ".intranet",
    ".private",
)
"""Names for this machine, a local network, reverse lookups, tests or non-DNS namespaces (RFC 2606, 6761,
6762 appendix G, 7686, 9476): never a public host (T7 review F3)."""


def public_host_problem(host: str) -> str | None:
    """Why ``host`` cannot be the public host name of a deployment, or ``None``. A lower-case DNS name of at
    least two labels: no port, scheme, path, wildcard, IP address, ``localhost`` or name reserved for local or
    test use (``example.org`` and its kind are allowed, so that a synthetic test can use them)."""
    if not host or host != host.strip().lower() or len(host) > MAX_HOST_CHARS:
        return "must be a lower-case DNS name of at most 253 characters"
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        return "must be a DNS name, not an IP address"
    labels = host.split(".")
    if len(labels) < MIN_HOST_LABELS or not all(_LABEL.fullmatch(label) for label in labels):
        return "must be a DNS name of at least two labels (letters, digits and hyphens)"
    if not _TOP_LABEL.fullmatch(labels[-1]):
        return "must end with an alphabetic top-level label"
    if host == "localhost" or host.endswith(_RESERVED_SUFFIXES):
        return "must not be a name reserved for this machine, a local network or tests"
    return None


@dataclass(frozen=True, slots=True)
class DeploymentFacts:
    """What the rules look at, read from the settings and the process environment by the composition."""

    environment: Environment
    portal_identity: str
    dev_secret_set: bool
    public_host: str | None
    log_level: str
    strip_exif: bool
    models_offline: bool


def deployment_problems(facts: DeploymentFacts) -> tuple[str, ...]:
    """Every rule the facts break, as ``setting: problem`` (no value is repeated). Empty when they may run."""
    problems: list[str] = []
    strict = facts.environment in STRICT_ENVIRONMENTS
    if facts.environment is Environment.PRODUCTION:
        if facts.public_host is None:
            problems.append("public_host: required in production (the name the TLS proxy serves)")
        else:
            reason = public_host_problem(facts.public_host)
            if reason is not None:
                problems.append(f"public_host: {reason}")
    elif facts.public_host is not None:
        problems.append("public_host: only a production deployment has a public host name")
    if strict:
        if facts.portal_identity != "off":
            problems.append(
                "portal_identity: the development identity never runs in staging or production; no "
                "production identity exists (D-Q34, D-Q42), so the portal and the guest guides stay off"
            )
        if facts.dev_secret_set:
            problems.append(
                "portal_dev_secret: a development secret must not be configured in staging or production"
            )
        if facts.log_level == "DEBUG":
            problems.append("log_level: DEBUG is for development only")
        if not facts.strip_exif:
            problems.append("strip_exif: photograph metadata must be stripped")
        if not facts.models_offline:
            problems.append(
                "HF_HUB_OFFLINE: must be 1 in staging and production: the encoder is never fetched at "
                "run time"
            )
    return tuple(problems)


def strict(environment: Environment) -> bool:
    return environment in STRICT_ENVIRONMENTS
