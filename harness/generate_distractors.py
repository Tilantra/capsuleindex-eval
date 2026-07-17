"""Generic distractor generator: synthetic engineering-notes documents that
share the gold docs' ENGINEERING vocabulary (latency, SLA, quota, cache,
escalation, schema) but describe DIFFERENT features, so they compete in
embedding space without ever holding a gold answer.

This is the pool that inflates the corpus from the 6 gold docs up to ~500.
Beyond 500, samedomain.py adds harder same-PRODUCT-space distractors.

Nothing here is proprietary -- the documents are fully templated below, and
`ensure_distractors(n)` regenerates the exact same files deterministically.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # repo root
DISTRACTOR_DIR = ROOT / "data" / "distractors"

_TOPICS = [
    ("payment webhook retry", "payments-platform"),
    ("search indexing pipeline", "search-infra"),
    ("auth token rotation", "identity"),
    ("image CDN cache warming", "media-delivery"),
    ("email digest batch job", "notifications-email"),
    ("fraud scoring model serving", "risk"),
    ("KYC document verification", "compliance"),
    ("order settlement reconciliation", "ledger"),
    ("push token cleanup sweeper", "messaging-infra"),
    ("rate limiter sharding", "gateway"),
    ("referral reward crediting", "growth"),
    ("cold storage archival", "data-platform"),
]


def _distractor_text(topic: str, team: str, idx: int) -> str:
    # Same-domain vocabulary (latency, SLA, quota, cache, escalation, schema) but a
    # DIFFERENT feature, so it competes in embedding space without holding the answer.
    return f"""# {topic.title()} — Engineering Notes (rev {idx})

## Overview
This document describes the {topic} subsystem owned by the {team} team. It covers the
service architecture, latency budget, quota handling, caching strategy, failure modes,
and the on-call escalation path. It is unrelated to price-alert delivery.

## Architecture
The {topic} service runs as a stateless worker pool behind the internal gateway. Requests
are sharded by tenant id. A background reconciler runs every {30 + idx % 90} seconds to
reconcile state and emit metrics. Hot state is kept in a Redis cluster keyed by tenant.

## SLA and quota
The target p99 latency is {120 + idx % 300} ms. Upstream provider quota for the {team}
integration is {1000 + idx * 7} requests per minute; when the quota is exhausted the worker
backs off with jitter and emits a quota-exhausted metric. Quota exhaustion here is degraded
service, not a delivery-SLA breach for price alerts.

## Data model
State is persisted in a document store with one record per tenant: id, status, attempts,
last_error, updated_at. A compound index on (tenant_id, updated_at) supports the sweeper.

## Failure modes
If Redis is unavailable the workers fall back to the document store at reduced throughput.
Stale tokens return a not-registered error and are pruned. Poison messages are dead-lettered
after {3 + idx % 5} attempts.

## On-call
Page the {team} on-call via the escalation policy. Step 1: check the worker dashboard.
Step 2: inspect the reconciler lag metric. Step 3: if lag exceeds threshold, scale the pool.
This runbook is specific to {topic} and does not govern price-alert FCM delivery.
"""


def ensure_distractors(n_needed: int) -> list:
    """Generate (name, text) for n generic distractors, cached on disk so a
    re-run reuses the identical corpus."""
    DISTRACTOR_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n_needed):
        topic, team = _TOPICS[i % len(_TOPICS)]
        name = f"distractor_{i:03d}_{team}.md"
        p = DISTRACTOR_DIR / name
        if not p.exists():
            p.write_text(_distractor_text(topic, team, i), encoding="utf-8")
        out.append((name, p.read_text(encoding="utf-8")))
    return out


if __name__ == "__main__":
    import sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 494
    docs = ensure_distractors(n)
    print(f"generated/loaded {len(docs)} generic distractors in {DISTRACTOR_DIR}")
