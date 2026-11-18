"""Deployment profiles and their fail-closed rules (tourism product T7, D-046 Proposed): the domain's rules,
the two settings, and that every problem is named at once without its value. SYNTHETIC host names only
(``example.org`` and ``.example`` names are reserved for documentation)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from eye_of_ra.config.settings import ENVIRONMENTS, Settings
from eye_of_ra.domain.deployment import (
    STRICT_ENVIRONMENTS,
    DeploymentFacts,
    Environment,
    deployment_problems,
    public_host_problem,
)
from eye_of_ra.interfaces.composition import (
    UnsupportedConfigurationError,
    check_settings,
    deployment_facts,
)

PUBLIC = "guide.example.org"


def _facts(environment: Environment, **changes: object) -> DeploymentFacts:
    values: dict[str, object] = {
        "environment": environment,
        "portal_identity": "off",
        "dev_secret_set": False,
        "public_host": PUBLIC if environment is Environment.PRODUCTION else None,
        "log_level": "INFO",
        "strip_exif": True,
        "models_offline": True,
    }
    values.update(changes)
    return DeploymentFacts(**values)  # type: ignore[arg-type]


def test_the_settings_and_the_domain_know_the_same_profiles() -> None:
    assert {environment.value for environment in Environment} == ENVIRONMENTS
    assert {Environment.STAGING, Environment.PRODUCTION} == STRICT_ENVIRONMENTS


@pytest.mark.parametrize("host", [PUBLIC, "eye-of-ra.example", "a-b.c-d.example.org", "xn--mgbh0fb.example"])
def test_a_public_host_is_a_dns_name(host: str) -> None:
    assert public_host_problem(host) is None


@pytest.mark.parametrize(
    "host",
    [
        "",
        "localhost",
        "app.localhost",
        "printer.local",
        "db.internal",
        "service.test",
        "nothing.invalid",
        "router.home.arpa",
        "127.0.0.1",
        "::1",
        "[::1]",
        "10.0.0.8",
        "guide",
        "guide.example.org:443",
        "https://guide.example.org",
        "guide.example.org/path",
        "*.example.org",
        "Guide.example.org",
        " guide.example.org",
        "-guide.example.org",
        "guide-.example.org",
        "guide..example.org",
        "guide.example.123",
        "guide.example.org.",
        ("a" * 63 + ".") * 4 + "org",
        # T7 review F3: more names for this machine, a local network, reverse lookups or non-DNS namespaces
        "localhost.localdomain",
        "printer.lan",
        "router.home",
        "intranet.corp",
        "wiki.intranet",
        "nas.private",
        "1.0.0.127.in-addr.arpa",
        "1.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.ip6.arpa",
        "hidden.onion",
        "name.alt",
    ],
)
def test_anything_else_is_refused_as_a_public_host(host: str) -> None:
    assert public_host_problem(host) is not None


def test_development_and_test_run_as_today() -> None:
    for environment in (Environment.DEVELOPMENT, Environment.TEST):
        facts = _facts(
            environment, portal_identity="fake", dev_secret_set=True, log_level="DEBUG", models_offline=False
        )
        assert deployment_problems(facts) == ()


def test_production_needs_its_public_host_and_staging_has_none() -> None:
    assert deployment_problems(_facts(Environment.PRODUCTION)) == ()
    assert deployment_problems(_facts(Environment.STAGING)) == ()
    missing = deployment_problems(_facts(Environment.PRODUCTION, public_host=None))
    assert missing == ("public_host: required in production (the name the TLS proxy serves)",)
    assert deployment_problems(_facts(Environment.PRODUCTION, public_host="127.0.0.1"))[0].startswith(
        "public_host: must be a DNS name"
    )
    for environment in (Environment.STAGING, Environment.DEVELOPMENT, Environment.TEST):
        problems = deployment_problems(_facts(environment, public_host=PUBLIC))
        assert problems == ("public_host: only a production deployment has a public host name",)


@pytest.mark.parametrize("environment", [Environment.STAGING, Environment.PRODUCTION])
def test_strict_profiles_never_run_the_development_identity_and_name_every_problem(
    environment: Environment,
) -> None:
    """No fallback from staging or production to development authentication (the T7 brief), and every
    problem at once, by its setting, without a value."""
    facts = _facts(
        environment,
        portal_identity="fake",
        dev_secret_set=True,
        log_level="DEBUG",
        strip_exif=False,
        models_offline=False,
    )
    problems = deployment_problems(facts)
    assert [problem.split(":")[0] for problem in problems] == [
        "portal_identity",
        "portal_dev_secret",
        "log_level",
        "strip_exif",
        "HF_HUB_OFFLINE",
    ]
    for name in ("portal_identity", "portal_dev_secret", "log_level", "strip_exif"):
        alone = deployment_problems(_facts(environment, **{_FACT[name]: _BAD[name]}))
        assert len(alone) == 1 and alone[0].startswith(name), name
    assert len(deployment_problems(_facts(environment, models_offline=False))) == 1


_FACT = {
    "portal_identity": "portal_identity",
    "portal_dev_secret": "dev_secret_set",
    "log_level": "log_level",
    "strip_exif": "strip_exif",
}
_BAD: dict[str, object] = {
    "portal_identity": "fake",
    "portal_dev_secret": True,
    "log_level": "DEBUG",
    "strip_exif": False,
}


def test_the_settings_refuse_an_unknown_profile_or_a_host_quietly_corrected() -> None:
    with pytest.raises(ValidationError, match="environment must be one of"):
        Settings(_env_file=None, environment="prod")
    for host in ("", " guide.example.org", "Guide.example.org"):
        with pytest.raises(ValidationError, match="public_host"):
            Settings(_env_file=None, public_host=host)
    assert Settings(_env_file=None).environment == "development"


def test_check_settings_fails_closed_for_every_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    """``check_settings`` runs before every command and in ``create_app``: a production configuration with
    the development identity is refused there, and the secret is never in the message."""
    secret = "SYNTHETIC-secret-of-at-least-thirty-two-bytes!!"  # noqa: S105 - synthetic
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    settings = Settings(
        _env_file=None,
        environment="production",
        public_host=PUBLIC,
        portal_identity="fake",
        portal_dev_secret=secret,
        portal_store_path=f"{tmp_path}/portal.sqlite3",
    )
    with pytest.raises(UnsupportedConfigurationError) as refused:
        check_settings(settings)
    message = str(refused.value)
    assert "portal_identity" in message and "portal_dev_secret" in message
    assert secret not in message and str(tmp_path) not in message
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    facts = deployment_facts(Settings(_env_file=None, environment="staging"))
    assert facts.models_offline is False
    assert deployment_facts(Settings(_env_file=None), {"HF_HUB_OFFLINE": "1"}).models_offline is True
    # T7 review F2: the Hugging Face library reads " 1" or "1 " as online, so the rule does too
    for value in (" 1", "1 ", "true", "yes", "0", ""):
        assert deployment_facts(Settings(_env_file=None), {"HF_HUB_OFFLINE": value}).models_offline is False
