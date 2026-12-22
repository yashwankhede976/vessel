"""Guard: committed env templates must never carry real secrets.

`.env.example` files are tracked and public. Any variable whose name suggests a
credential must be empty or an obvious placeholder. Failure messages name the
variable only - never its value.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = [
    REPO_ROOT / ".env.example",
    REPO_ROOT / "backend" / ".env.example",
    REPO_ROOT / "frontend" / ".env.example",
    REPO_ROOT / "docker" / ".env.example",
]

SENSITIVE_NAME = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASSWD|PWD)", re.IGNORECASE)
PLACEHOLDER_HINTS = (
    "changeme", "change-me", "your", "example", "replace", "generate",
    "dev-insecure", "placeholder", "xxx", "<", "...",
)


def _assignments(path: Path):
    for number, raw in enumerate(path.read_text(errors="ignore").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        yield number, name.strip(), value.strip().strip("\"'")


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_template_contains_no_real_secrets(template: Path):
    if not template.exists():
        pytest.skip(f"{template} not present")
    offenders = []
    for number, name, value in _assignments(template):
        if not SENSITIVE_NAME.search(name) or not value:
            continue
        if any(hint in value.lower() for hint in PLACEHOLDER_HINTS):
            continue
        offenders.append(f"line {number}: {name}")
    assert not offenders, (
        "Env template holds non-placeholder credential values (names only): "
        + ", ".join(offenders)
    )
