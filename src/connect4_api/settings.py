from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from connect4_api.mods import REGISTRY


class Settings(BaseSettings):
    """Read from environment variables prefixed with ``CONNECT4_``, or a ``.env`` file."""

    model_config = SettingsConfigDict(env_prefix="CONNECT4_", env_file=".env", extra="ignore")

    max_sessions: int = 50
    session_ttl_seconds: float = 60 * 60
    ai_move_delay_seconds: float = 0.5
    """Pause before each AI move, so that people watching can follow the game."""
    default_mods: list[str] = []
    """Mods of sessions created without choosing any: classic rules unless set. As an environment variable, a JSON
    list, e.g. ``["dual_colors"]``."""

    @field_validator("default_mods")
    @classmethod
    def _known_mods(cls, names: list[str]) -> list[str]:
        unknown = [n for n in names if n not in REGISTRY]
        if unknown:
            raise ValueError(f"Unknown mods: {unknown}. Available: {sorted(REGISTRY)}")
        return names
