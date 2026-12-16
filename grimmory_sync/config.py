import os
import sys
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

CONFIG_FILE = Path(os.environ.get("GRIMMORY_SYNC_CONFIG",
                                  Path.home() / ".config/grimmory-sync/config.toml"))
STATE_DIR = Path(os.environ.get("GRIMMORY_SYNC_STATE",
                                Path.home() / ".local/share/grimmory-sync"))

ENV_VARS = {
    "url": "GRIMMORY_URL",
    "user": "GRIMMORY_USER",
    "password": "GRIMMORY_PASSWORD",
    "backend": "GRIMMORY_SYNC_BACKEND",
    "claude_model": "CLAUDE_MODEL",
    "claude_effort": "CLAUDE_EFFORT",
    "ollama_url": "OLLAMA_URL",
    "ollama_model": "OLLAMA_MODEL",
}
REQUIRED = ("url", "user", "password")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    url: str = ""
    user: str = ""
    password: str = ""
    backend: str = "claude-code"
    claude_model: str = "claude-sonnet-5-5"
    claude_effort: str = "medium"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"

    def missing(self):
        return [name for name in REQUIRED if not getattr(self, name)]


def load_settings(path=CONFIG_FILE, env=os.environ):
    values = {}
    if path.exists():
        if path.stat().st_mode & 0o077:
            print(f"Warning: other users can read {path}. Run: chmod 600 {path}", file=sys.stderr)
        with open(path, "rb") as f:
            values = tomllib.load(f)
    known = {f.name for f in fields(Settings)}
    unknown = set(values) - known
    if unknown:
        raise ConfigError(f"unknown settings in {path}: {', '.join(sorted(unknown))}")
    for name, var in ENV_VARS.items():
        if env.get(var):
            values[name] = env[var]
    values = {name: str(value) for name, value in values.items()}
    for name in ("url", "ollama_url"):
        if name in values:
            values[name] = values[name].rstrip("/")
    return Settings(**values)
