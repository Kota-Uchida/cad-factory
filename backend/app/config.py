"""Settings from environment variables and the repo-root ``.env`` (see ``.env.example``)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
CONTRACT_DIR = REPO_DIR / "contract"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_DIR / ".env", extra="ignore")

    llm_provider: str = "openai"  # "openai" (default), "anthropic", or "mock" (scripted demo)
    openai_api_key: str = ""
    openai_planner_model: str = "gpt-6.2-sol"
    openai_worker_model: str = "gpt-6.2-sol"
    openai_vision_model: str = "gpt-6.2-sol"
    anthropic_api_key: str = ""
    claude_orchestrator_model: str = "claude-opus-5-5"  # planner, brief chat, design review
    claude_worker_model: str = "claude-sonnet-5-5"  # CAD workers
    claude_effort: str = "medium"  # low | medium | high | xhigh | max

    workspace_dir: str = ""  # design repo location; default <repo>/workspace (demo: workspace_demo)
    allow_remote: bool = False  # serve clients other than this machine (no auth: SECURITY.md)
    cadfactory_build_memory_mb: int = 4096  # per part build (agent-written code)
    cadfactory_build_file_mb: int = 512
    mock_intent: bool = False  # keyword rules instead of the vision model (always with mock)
    runout_enabled: bool = False
    max_parallel_agents: int = 4
    visual_review: bool = True  # agents can ask a vision model to look at their part (§6.2)
    auto_checks: bool = True  # engineering checks after merges and for agents (DESIGN §6.1)

    # LLM_PROVIDER=mock pacing: 1.0 = the scripted demo's own timing, 2.0 = twice as fast.
    mock_speed: float = 1.0
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
