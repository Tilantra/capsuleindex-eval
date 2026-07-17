"""The parity layer (plan §5): one place defining the shared LLM + embedder
that every adapter must use for generation/judging. Ingestion pipelines are
allowed to use their own internal LLM calls (that's the thing under test);
this module only pins what has to stay CONSTANT across systems.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT.parent / ".env")

# Shared generation/judge model -- every adapter's retrieve() output gets
# answered and judged with this, never the framework's own default.
LLM = dict(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
    model=os.getenv("BENCH_GEN_MODEL", "deepseek/deepseek-v3.2"),
)

# Shared embedder for adapters that need one directly (vector baseline, mem0).
# Local MiniLM keeps Phase 0 at $0; swap to OpenAI text-embedding-3-small for
# the full run if embedding parity across all adapters becomes load-bearing.
EMBED = dict(
    provider=os.getenv("BENCH_EMBED_PROVIDER", "local"),  # "local" | "openai"
    model=os.getenv("BENCH_EMBED_MODEL", "all-MiniLM-L6-v2"),
    api_key=os.environ.get("OPENAI_API_KEY", ""),
)


# Multi-key rotation for parallel ingestion (plan §21): several PageIndex-OSS
# workers hitting one OpenRouter key contend for the same per-key rate limit,
# which is why parallelizing ingestion didn't buy the expected wall-clock win.
# OPENROUTER_API_KEYS is a csv pool; falls back to the single LLM["api_key"]
# when unset so this is a no-op for anyone not doing bulk ingestion.
_KEY_POOL = [k.strip() for k in os.getenv("OPENROUTER_API_KEYS", "").split(",") if k.strip()] \
    or [LLM["api_key"]]


def openrouter_key_for(worker_id: int) -> str:
    """Deterministically round-robin an OpenRouter key by worker_id so each
    parallel ingestion worker gets its own key instead of all of them
    contending on one."""
    return _KEY_POOL[worker_id % len(_KEY_POOL)]


def assert_parity(model_used: str) -> None:
    """Fail loudly if an adapter's generation call didn't hit the configured
    model (plan §16 risk: frameworks silently falling back to their own
    OpenAI defaults)."""
    if model_used != LLM["model"]:
        raise RuntimeError(
            f"parity violation: expected model={LLM['model']!r}, got {model_used!r}"
        )
