"""Persist a single ``KEY=VALUE`` into the project ``.env`` (and live process).

Lets the in-app settings UI save API credentials for a non-developer without
editing files by hand. Secrets are written only to ``.env`` (git-ignored) and
mirrored into ``os.environ`` so they take effect immediately — never logged.
"""
from __future__ import annotations

import os
from pathlib import Path

import config


def set_env_var(name: str, value: str, env_path: Path | None = None) -> None:
    """Upsert ``name=value`` in .env (updating the existing line if present)."""
    path = Path(env_path) if env_path is not None else (config.BASE_DIR / ".env")
    value = (value or "").strip()
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    prefix = f"{name}="
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith(prefix):
            lines[i] = f"{name}={value}"
            break
    else:
        lines.append(f"{name}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ[name] = value  # reflect immediately in the running process
