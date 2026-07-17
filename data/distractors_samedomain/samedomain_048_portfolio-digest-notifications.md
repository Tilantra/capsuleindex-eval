# Portfolio Digest Notifications — Feature Notes (rev 48)

## What it is
A daily push notification summarising each user's portfolio movement. Unlike price
alerts, digests are scheduled, not price-triggered: they fire at the user's chosen
hour regardless of market movement.

## Delivery
Digests are delivered as push notifications through the shared mobile push
infrastructure. The digest batch is throttled to 5000 sends per minute to stay
well inside push-provider limits; a digest that cannot send within its hour is
dropped, never queued to the next day. Delivery is best-effort — there is no
delivery SLA for digests, which is an explicit product decision.

## Wallet balance snapshot
Each digest embeds the user's wallet balance snapshot taken at composition time.
Snapshots read from the balance read-replica, never the ledger primary. A stale
snapshot (up to 18 minutes old) is acceptable for digest purposes.

## On-call notes
Digest delivery failures are NOT paged: check the digest dashboard during business
hours. If more than 6% of a day's digests fail, file a ticket with the
messaging platform team. Digest issues never escalate to the price-alert or
withdrawal on-call rotations.
