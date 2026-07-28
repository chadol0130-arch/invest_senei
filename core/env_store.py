"""Persist a single ``KEY=VALUE`` into the project ``.env`` (and live process).

Lets the in-app settings UI save API credentials for a non-developer without
editing files by hand. Secrets are written only to ``.env`` (git-ignored) and
mirrored into ``os.environ`` so they take effect immediately — never logged.

Robustness: the existing file may have been hand-edited on Korean Windows
(CP949/ANSI), so reads fall back across encodings, and the rewrite is atomic
(temp file + replace) so a crash mid-save can never truncate other keys.
"""
from __future__ import annotations

import os
from pathlib import Path

import config


def _read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return data.decode(enc).splitlines()
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("latin-1").splitlines()  # never raises


def set_env_var(name: str, value: str, env_path: Path | None = None) -> None:
    """Upsert ``name=value`` in .env (updating the existing line if present)."""
    path = Path(env_path) if env_path is not None else (config.BASE_DIR / ".env")
    value = (value or "").strip()
    lines = _read_lines(path)
    prefix = f"{name}="
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith(prefix):
            lines[i] = f"{name}={value}"
            break
    else:
        lines.append(f"{name}={value}")

    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, path)  # atomic on the same filesystem
    os.environ[name] = value  # reflect immediately in the running process
