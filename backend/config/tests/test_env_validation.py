"""validate_production_settings: production must refuse unsafe configuration."""
import pytest
from django.core.exceptions import ImproperlyConfigured

from config.env_validation import validate_production_settings

DEV_KEY = "dev-insecure-change-me"
GOOD = dict(
    is_production=True, secret_key="s" * 40, dev_insecure_secret_key=DEV_KEY, debug=False,
    database_url="postgres://u:p@db.example/vessel", allowed_hosts=["api.example.com"],
)


def _call(**over):
    return validate_production_settings(**{**GOOD, **over})


def test_valid_production_configuration_passes():
    assert _call() is None


def test_non_production_never_raises_even_when_everything_is_unsafe():
    assert _call(is_production=False, secret_key="", debug=True, database_url="",
                 allowed_hosts=[]) is None


@pytest.mark.parametrize("secret, fragment", [
    ("", "SECRET_KEY is missing"),
    (DEV_KEY, "SECRET_KEY is missing"),
    ("short", "too short"),
    ("x" * 31, "too short"),
])
def test_weak_secret_keys_are_rejected(secret, fragment):
    with pytest.raises(ImproperlyConfigured, match=fragment):
        _call(secret_key=secret)


def test_the_32_character_boundary_is_accepted():
    assert _call(secret_key="k" * 32) is None


def test_debug_must_be_off():
    with pytest.raises(ImproperlyConfigured, match="DEBUG must be false"):
        _call(debug=True)


@pytest.mark.parametrize("url, fragment", [
    ("", "DATABASE_URL is not set"),
    ("sqlite:////tmp/x.db", "points at SQLite"),
])
def test_a_real_database_is_required(url, fragment):
    with pytest.raises(ImproperlyConfigured, match=fragment):
        _call(database_url=url)


@pytest.mark.parametrize("hosts", [[], [""], ["localhost"], ["localhost", "127.0.0.1"]])
def test_allowed_hosts_must_name_a_real_host(hosts):
    with pytest.raises(ImproperlyConfigured, match="DJANGO_ALLOWED_HOSTS"):
        _call(allowed_hosts=hosts)


def test_all_problems_are_reported_together_without_leaking_the_secret():
    secret = "super-secret-but-short"
    with pytest.raises(ImproperlyConfigured) as exc:
        _call(secret_key=secret, debug=True, database_url="")
    message = str(exc.value)
    assert message.count("\n  - ") == 3
    assert secret not in message  # names only, never values
