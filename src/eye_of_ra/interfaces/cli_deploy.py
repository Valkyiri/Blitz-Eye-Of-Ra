"""``eye-of-ra check-config``: the deployment profile in effect (tourism product T7, D-046 Proposed).

The settings and the profile's rules are checked by ``cli.main`` before any command runs: a configuration
that breaks a rule never reaches this command (exit 2, every problem named, no value repeated). What this
command adds is a statement of what was accepted, for a deployment script to run before ``serve`` (the
systemd template's ``ExecStartPre``). It prints names and switches only: never a secret, and no path.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.deployment import Environment, strict

EXIT_OK = 0


def register(commands: Any, settings: Settings) -> None:
    del settings
    check = commands.add_parser(
        "check-config",
        help="state the deployment profile in effect (the settings were already checked; exit 2 if not)",
    )
    check.add_argument("--json", action="store_true", help="print the summary as JSON")
    check.set_defaults(handler=cmd_check_config)


def summary(settings: Settings) -> dict[str, Any]:
    """What a deployment needs to know, without a secret or a path."""
    environment = Environment(settings.environment)
    portal_on = settings.portal_identity != "off"
    return {
        "configuration": "ok",
        "environment": environment.value,
        "strict_rules": strict(environment),
        "public_host": settings.public_host,
        "listens_on": "loopback only",
        "portal": settings.portal_identity,
        "guest_guides": "on" if portal_on else "off",
        "portal_store": "set" if settings.portal_store_path is not None else "not set",
        "models_offline": os.environ.get("HF_HUB_OFFLINE") == "1",
        "log_level": settings.log_level,
        "guest_retention_days": settings.guest_retention_days,
        "uploads_stored": False,
    }


def cmd_check_config(args: argparse.Namespace, settings: Settings) -> int:
    facts = summary(settings)
    if args.json:
        print(json.dumps(facts, indent=2))
        return EXIT_OK
    for name, value in facts.items():
        shown = "yes" if value is True else "no" if value is False else ("none" if value is None else value)
        print(f"{name.replace('_', ' ')}: {shown}")
    return EXIT_OK
