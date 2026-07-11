"""Tests for the .env upsert helper (no real .env is touched)."""
import os

from core import env_store


def test_set_env_var_creates_and_updates(tmp_path):
    env = tmp_path / ".env"
    env.write_text("EXISTING=1\n", encoding="utf-8")

    env_store.set_env_var("TOSS_APP_KEY", "abc", env_path=env)
    text = env.read_text(encoding="utf-8")
    assert "EXISTING=1" in text
    assert "TOSS_APP_KEY=abc" in text
    assert os.environ["TOSS_APP_KEY"] == "abc"

    # Updating rewrites the same line (no duplicate)
    env_store.set_env_var("TOSS_APP_KEY", "xyz", env_path=env)
    text = env.read_text(encoding="utf-8")
    assert text.count("TOSS_APP_KEY=") == 1
    assert "TOSS_APP_KEY=xyz" in text
    assert os.environ["TOSS_APP_KEY"] == "xyz"


def test_set_env_var_strips_whitespace(tmp_path):
    env = tmp_path / ".env"
    env_store.set_env_var("TOSS_APP_SECRET", "  secret  ", env_path=env)
    assert "TOSS_APP_SECRET=secret" in env.read_text(encoding="utf-8")
