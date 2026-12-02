from __future__ import annotations

import shutil

import pytest

from forge import secrets

# Built at runtime so this file never contains a literal credential.
FAKE_AWS = "AKIA" + "Z" * 16
FAKE_DB = "mongodb+srv://admin:" + "hunter22" + "@cluster.example.net/db"


@pytest.fixture
def no_gitleaks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: None)


@pytest.mark.usefixtures("no_gitleaks")
@pytest.mark.parametrize("text", [FAKE_AWS, FAKE_DB, "-----BEGIN RSA PRIVATE KEY-----"])
def test_fallback_patterns_catch_secrets(text: str) -> None:
    assert secrets.scan(f"+ key = '{text}'")


@pytest.mark.usefixtures("no_gitleaks")
def test_fallback_ignores_ordinary_code() -> None:
    assert secrets.scan("+ url = 'mongodb://localhost:27017/db'") == []
    assert secrets.scan("") == []


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks not installed")
def test_gitleaks_reports_rule_ids_not_values() -> None:
    found = secrets.scan(f'aws_access_key_id = "{FAKE_AWS}"\naws_secret = "{"Ab1/" * 10}"\n')
    assert found
    assert all(FAKE_AWS not in f for f in found)
