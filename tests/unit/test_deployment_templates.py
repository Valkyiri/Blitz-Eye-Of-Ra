"""The deployment templates under ``deploy/`` (tourism product T7, D-046 Proposed): checked as text, since no
proxy, host or init system is installed here (NOT DEPLOYED, NOT VERIFIED on a server). The environment
examples are loaded through the real settings and profile rules with SYNTHETIC placeholder values."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from eye_of_ra.config.settings import REPOSITORY_ROOT, Settings
from eye_of_ra.domain.deployment import public_host_problem
from eye_of_ra.interfaces.composition import check_settings

DEPLOY = REPOSITORY_ROOT / "deploy"
NGINX = (DEPLOY / "nginx" / "eye-of-ra.conf.template").read_text(encoding="utf-8")
PROXY = (DEPLOY / "nginx" / "eye-of-ra-proxy.conf.template").read_text(encoding="utf-8")
UNIT = (DEPLOY / "systemd" / "eye-of-ra.service.template").read_text(encoding="utf-8")
PLACEHOLDERS = {
    "PUBLIC_HOST": "guide.example.org",
    "STATE_DIR": "/var/lib/eye-of-ra",
    "CONFIG_DIR": "/etc/eye-of-ra",
    "APP_DIR": "/opt/eye-of-ra",
    "SERVICE_PORT": "8000",
}
SECRET_SHAPES = re.compile(
    r"PORTAL_DEV_SECRET|BEGIN [A-Z ]*PRIVATE KEY|dev1\.[A-Za-z0-9_-]{20,}|password\s*=|[A-Za-z0-9+/]{40,}"
)


def _templates() -> list[Path]:
    return sorted(path for path in DEPLOY.rglob("*") if path.is_file())


def _active(text: str) -> list[str]:
    """The lines that take effect: no comment, no blank."""
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def test_every_file_says_it_is_a_template_and_holds_no_secret() -> None:
    files = _templates()
    assert {path.relative_to(DEPLOY).as_posix() for path in files} == {
        "env/production.env.example",
        "env/staging.env.example",
        "nginx/eye-of-ra-proxy.conf.template",
        "nginx/eye-of-ra.conf.template",
        "systemd/eye-of-ra.service.template",
    }
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "TEMPLATE" in text, path
        assert SECRET_SHAPES.search(text) is None, path
        assert "\r\n" not in text and "C:\\" not in text and "/Users/" not in text, path


def _environment(name: str, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in _active((DEPLOY / "env" / name).read_text(encoding="utf-8")):
        key, _, value = line.partition("=")
        for placeholder, filled in PLACEHOLDERS.items():
            value = value.replace("{{" + placeholder + "}}", filled)
        assert "{{" not in value, line
        values[key] = value
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return values


def test_the_production_example_passes_the_production_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    values = _environment("production.env.example", monkeypatch)
    assert values["EYE_OF_RA_ENVIRONMENT"] == "production" and values["EYE_OF_RA_PORTAL_IDENTITY"] == "off"
    assert values["HF_HUB_OFFLINE"] == "1"
    settings = Settings(_env_file=None)
    check_settings(settings)  # every rule of the production profile
    assert settings.public_host == PLACEHOLDERS["PUBLIC_HOST"]
    assert public_host_problem(PLACEHOLDERS["PUBLIC_HOST"]) is None


def test_the_staging_example_passes_the_staging_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    values = _environment("staging.env.example", monkeypatch)
    assert "EYE_OF_RA_PUBLIC_HOST" not in values  # staging is loopback only
    check_settings(Settings(_env_file=None))


def test_the_proxy_forwards_to_loopback_over_tls_only() -> None:
    active = _active(NGINX)
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in active
    assert "ssl_reject_handshake on;" in active  # another name gets no certificate
    assert "return 308 https://{{PUBLIC_HOST}}$request_uri;" in active  # never the request's own Host
    assert "return 444;" in active
    assert sum(1 for line in active if line.startswith("listen 80")) == 2  # the redirect and the refusal only
    assert "server_tokens off;" in active and active.count("access_log off;") >= 4  # every server (FR-B1)
    # every default server refuses: the HTTPS one too, not only by its handshake (T7 review F4)
    assert active.count("return 444;") == 2 and active.index("server_tokens off;") < active.index("server {")
    assert not any("add_header" in line for line in active)  # the service sends its own security headers
    upstream = [line for line in _active(PROXY) if line.startswith("proxy_pass")]
    assert upstream == ["proxy_pass http://127.0.0.1:{{SERVICE_PORT}};"]
    proxy = _active(PROXY)
    assert "proxy_set_header Host $host;" in proxy  # the service sees the public name
    assert 'proxy_set_header X-Forwarded-For "";' in proxy  # no client address is passed on
    assert not any("proxy_pass" in line for line in active)  # every location goes through the include


@pytest.mark.parametrize(
    "location",
    [
        "location = /v1/metrics { return 404; }",
        "location = /v1/ready { return 404; }",
        "location ^~ /v1/portal/ { return 404; }",
        "location ^~ /v1/guest/ { return 404; }",
        "location = /portal { return 404; }",
        "location = /guide { return 404; }",
    ],
)
def test_the_proxy_never_forwards_the_operator_routes_or_the_development_portal(location: str) -> None:
    assert location in _active(NGINX)


def test_the_proxy_buffers_no_more_than_the_service_accepts() -> None:
    limit = re.search(r"client_max_body_size (\d+)m;", NGINX)
    assert limit is not None
    service_limit = Settings(_env_file=None).max_image_bytes
    assert int(limit.group(1)) * 1024 * 1024 >= service_limit  # the service's own limit decides
    timeout = re.search(r"proxy_read_timeout (\d+)s;", PROXY)
    assert timeout is not None
    defaults = Settings(_env_file=None)
    # the service answers its own time-outs (503 with Retry-After) before the proxy gives up (FR-B3)
    assert int(timeout.group(1)) > defaults.upload_wait_seconds + defaults.processing_timeout_seconds


def test_the_unit_checks_the_configuration_first_and_confines_the_service() -> None:
    active = _active(UNIT)
    assert "ExecStartPre={{APP_DIR}}/.venv/bin/eye-of-ra check-config" in active
    serve = "ExecStart={{APP_DIR}}/.venv/bin/eye-of-ra serve --host 127.0.0.1 --port {{SERVICE_PORT}}"
    assert serve in active
    for setting in (
        "User=eyeofra",
        "NoNewPrivileges=yes",
        "ProtectSystem=strict",
        "ProtectHome=yes",
        "PrivateTmp=yes",
        "ReadWritePaths={{STATE_DIR}}/hf-cache",
        "ReadOnlyPaths={{STATE_DIR}}/artifacts {{STATE_DIR}}/store",
        "SystemCallFilter=@system-service",
        "ProtectProc=invisible",
        "IPAddressDeny=any",
        "IPAddressAllow=localhost",
        "UMask=0077",
        "CapabilityBoundingSet=",
        "RestartPreventExitStatus=2",  # a refused configuration is not retried in a loop (FR-B4)
        "StartLimitBurst=5",
    ):
        assert setting in active, setting
    assert not any(line.startswith(("Environment=", "User=root")) for line in active)  # no inline secret


def test_the_configuration_reference_names_every_setting() -> None:
    """DEPLOYMENT.md §3 lists every ``EYE_OF_RA_`` variable the service reads: a setting added without its
    documentation fails here."""
    reference = (REPOSITORY_ROOT / "DEPLOYMENT.md").read_text(encoding="utf-8")
    missing = [
        f"EYE_OF_RA_{name.upper()}"
        for name in Settings.model_fields
        if f"`EYE_OF_RA_{name.upper()}`" not in reference
    ]
    assert missing == []
    assert "`HF_HUB_OFFLINE`" in reference
