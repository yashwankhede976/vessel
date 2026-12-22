"""The Docker build context must never include secrets or local state.

The context is the repository root, so .dockerignore is the only thing standing
between a developer's local env file and a published image layer.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

REQUIRED = [
    "**/.env",          # env files...
    "**/.env.*",        # ...including .env.local / .env.production
    "!**/.env.example", # ...but keep the documented templates
    "**/*.pem",
    "**/*.key",
    "**/db.sqlite3",
    "**/.venv",
    "**/node_modules",
    ".git",
]


def _patterns() -> list[str]:
    path = REPO_ROOT / ".dockerignore"
    return [
        line.strip() for line in path.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_dockerignore_excludes_secrets_and_local_state():
    patterns = _patterns()
    missing = [p for p in REQUIRED if p not in patterns]
    assert not missing, f".dockerignore is missing: {missing}"


def test_env_template_exception_comes_after_the_wildcard():
    """A negation only works if it follows the rule it overrides."""
    patterns = _patterns()
    assert patterns.index("!**/.env.example") > patterns.index("**/.env.*")
