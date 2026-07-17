"""Same-domain distractors: documents from the SAME product space as the gold
docs (crypto-exchange features touching alerts, wallets, notifications, prices,
INR payouts, KYC) so they compete on product vocabulary, not just engineering
vocabulary.

Why: the generic distractors (generate_distractors.ensure_distractors) share engineering
terms (SLA, quota, Redis, escalation) but not the product domain — measured
result: a dense-retrieval baseline did NOT degrade 105 -> 500 docs because
"price alert" / "wallet withdrawal" phrasing still uniquely identifies the
gold docs even amid the generic distractors. These docs close that loophole: they legitimately
discuss alerts, wallets, withdrawals, notifications and INR amounts — but for
DIFFERENT features, so they still hold no gold answers.

Deliberately different numbers/mechanisms from the gold docs everywhere a
number appears, so no distractor accidentally contains a gold ground truth.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # benchmarks/
SAMEDOMAIN_DIR = ROOT / "data" / "distractors_samedomain"

# (topic-slug, team, body-template) — {i} and derived numbers vary per revision
_TEMPLATES = [
    ("portfolio-digest-notifications", "engagement", """# Portfolio Digest Notifications — Feature Notes (rev {i})

## What it is
A daily push notification summarising each user's portfolio movement. Unlike price
alerts, digests are scheduled, not price-triggered: they fire at the user's chosen
hour regardless of market movement.

## Delivery
Digests are delivered as push notifications through the shared mobile push
infrastructure. The digest batch is throttled to {throttle} sends per minute to stay
well inside push-provider limits; a digest that cannot send within its hour is
dropped, never queued to the next day. Delivery is best-effort — there is no
delivery SLA for digests, which is an explicit product decision.

## Wallet balance snapshot
Each digest embeds the user's wallet balance snapshot taken at composition time.
Snapshots read from the balance read-replica, never the ledger primary. A stale
snapshot (up to {stale} minutes old) is acceptable for digest purposes.

## On-call notes
Digest delivery failures are NOT paged: check the digest dashboard during business
hours. If more than {failpct}% of a day's digests fail, file a ticket with the
messaging platform team. Digest issues never escalate to the price-alert or
withdrawal on-call rotations.
"""),
    ("staking-rewards-crediting", "earn", """# Staking Rewards Crediting — Engineering Notes (rev {i})

## Overview
Credits staking rewards to user wallets every epoch. This is a wallet CREDIT flow —
it shares the wallet balance store with withdrawals but runs a completely separate
pipeline with its own ledger account pair.

## Crediting cycle
An epoch closes every {epoch} hours. Reward calculation runs as a batch job, then the
Ledger Service performs a double-entry credit: rewards-payable is debited and each
user's wallet balance credited. Crediting a single epoch must finish within
{credsla} hours of epoch close — this is an internal target, not a user-facing SLA.

## Failure handling
A failed credit batch is re-run from the last checkpoint; per-user credits are
idempotent on (user_id, epoch_id), so a re-run never double-credits a wallet.
Rewards never expire and are never reversed once posted.

## Monitoring
`staking.credit_lag_hours` alerts at > {credsla} hours. Reward complaints are handled
by the earn team; do not route them to the withdrawal on-call.
"""),
    ("deposit-tracking", "payments-in", """# INR Deposit Tracking — Engineering Notes (rev {i})

## Overview
Tracks inbound INR bank transfers until they appear in the user's wallet. Deposits
are the opposite flow from withdrawals and share none of the withdrawal service's
code paths.

## Crediting
The bank pushes settlement files every {settle} minutes. A matched deposit credits the
user's wallet balance via the Ledger Service (double-entry: bank-suspense debited,
wallet credited). Unmatched transfers park in a suspense queue reviewed hourly.
Deposits are credited within {depsla} minutes of the bank file arriving — displayed
in-app as "usually under {depslamin} minutes".

## Night processing
Bank settlement files do not arrive between {nightstart}:00 AM and {nightend}:00 AM IST;
deposits initiated late at night credit after the morning file. This is unrelated to
any outbound payout cutoff.

## On-call
`deposits.suspense_depth` alerts at > {suspense}. Check the bank file feed first —
if files are arriving, the matcher is the problem; escalate to payments-in.
"""),
    ("price-feed-ingestion", "market-data", """# Price Feed Ingestion — Engineering Notes (rev {i})

## Overview
Ingests live prices from {nex} upstream exchanges and publishes the blended price every
{tick} seconds. Every price-consuming feature (trading, alerts, portfolio) reads from
this feed; this document covers only the feed itself.

## Blending
Outlier quotes more than {outlier}% from the median are discarded. If fewer than
{minsrc} sources are healthy, the feed enters degraded mode and publishes the last
good blend with a staleness flag — consumers decide their own degraded behavior.

## Staleness contract
The feed guarantees a fresh blend every {tick} seconds under normal operation and
never serves a price older than {maxstale} seconds without the staleness flag set.
Downstream feature SLAs (alerting, trading) are those features' own responsibility.

## On-call
`pricefeed.stale_seconds` pages at > {maxstale}. Restarting the blender is safe: it
is stateless and re-subscribes to all upstreams in under {restart} seconds.
"""),
    ("watchlist-sync", "mobile-platform", """# Watchlist Sync — Engineering Notes (rev {i})

## Overview
Syncs each user's coin watchlist across devices. Watchlists are often confused with
price alerts in support tickets — a watchlist entry is passive and never notifies.

## Sync mechanics
Device edits merge through a last-writer-wins CRDT stored per user. Sync runs on app
foreground and every {sync} minutes in background. A conflicting edit made offline on
two devices resolves to the most recent timestamp at next sync.

## Limits
Watchlists cap at {cap} coins. The cap is enforced client-side and revalidated
server-side; exceeding entries are trimmed oldest-first, silently.

## Support notes
"My coin disappeared from my list" is almost always the trim rule or a merge losing
an offline edit. This has nothing to do with alert delivery or notification quotas.
"""),
    ("referral-inr-payout", "growth", """# Referral INR Payout — Engineering Notes (rev {i})

## Overview
Pays referral bonuses in INR to users' wallet balances. This is an internal wallet
credit — it never touches bank rails and has no relation to the withdrawal payout
path.

## Crediting rules
Bonuses post after the referred user completes their first trade, with a {hold}-day
anti-fraud hold. Credits are idempotent on (referrer_id, referred_id): a re-run of
the crediting job cannot double-pay. The bonus amount is fixed per campaign and
capped at {capamt} INR per referrer per month.

## Clawback
Fraudulent referrals are clawed back by a compensating ledger entry within the hold
window; after the hold posts, bonuses are final. Clawback disputes go to the growth
team, never to payments on-call.

## Monitoring
`referral.credit_backlog` alerts at > {backlog} pending credits. The crediting job is
safe to re-run at any time.
"""),
]


def _fill(t: str, i: int) -> str:
    return t.format(
        i=i, throttle=2000 + (i % 7) * 500, stale=10 + i % 20, failpct=3 + i % 5,
        epoch=6 + (i % 3) * 6, credsla=4 + i % 4, settle=15 + (i % 4) * 15,
        depsla=25 + (i % 5) * 5, depslamin=30 + (i % 3) * 15,
        nightstart=1 + i % 2, nightend=5 + i % 2, suspense=200 + i * 3,
        nex=4 + i % 4, tick=2 + i % 4, outlier=3 + i % 5, minsrc=2 + i % 2,
        maxstale=20 + (i % 5) * 10, restart=10 + i % 20,
        sync=15 + (i % 4) * 15, cap=50 + (i % 5) * 25,
        hold=7 + (i % 3) * 7, capamt=5000 + (i % 5) * 1000, backlog=500 + i * 10,
    )


def ensure_samedomain(n_needed: int) -> list:
    """Generate (name, text) for n same-domain distractors, cached on disk."""
    SAMEDOMAIN_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n_needed):
        slug, team, template = _TEMPLATES[i % len(_TEMPLATES)]
        name = f"samedomain_{i:03d}_{slug}.md"
        p = SAMEDOMAIN_DIR / name
        if not p.exists():
            p.write_text(_fill(template, i), encoding="utf-8")
        out.append((name, p.read_text(encoding="utf-8")))
    return out
