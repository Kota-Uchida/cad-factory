"""Provider dispatch: the same calls on OpenAI or Anthropic (LLM_PROVIDER).

``mock`` is handled by the callers (scripted demo agents, ``demo/mock.py``).
"""

from __future__ import annotations

from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .orchestrator import Orchestrator, WorkerState

REAL_PROVIDERS = ("openai", "anthropic")


def module(orch: Orchestrator) -> ModuleType:
    if orch.provider == "openai":
        from . import openai_agent

        return openai_agent
    if orch.provider == "anthropic":
        from . import anthropic_agent

        return anthropic_agent
    raise RuntimeError(f"LLM_PROVIDER={orch.provider} has no model calls")


async def structured(orch: Orchestrator, *, system: str, user: str, schema: dict, name: str,
                     session: Any = None, images: list[str] | None = None) -> tuple[dict, Any]:
    """A JSON answer that matches ``schema``; returns (data, session handle to continue).
    ``images``: data URLs (image/png or image/jpeg) shown to the model after the text; such
    a call goes to the provider's vision model."""
    return await module(orch).structured(orch, system=system, user=user, schema_=schema,
                                         name=name, session=session, images=images or [])


async def run_worker(orch: Orchestrator, st: WorkerState, prompt: str, resume: Any = None) -> None:
    mod = module(orch)
    run = mod.run_openai_worker if mod.__name__.endswith("openai_agent") \
        else mod.run_anthropic_worker
    await run(orch, st, prompt, resume=resume)
