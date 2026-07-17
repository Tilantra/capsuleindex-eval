# Watchlist Sync — Engineering Notes (rev 28)

## Overview
Syncs each user's coin watchlist across devices. Watchlists are often confused with
price alerts in support tickets — a watchlist entry is passive and never notifies.

## Sync mechanics
Device edits merge through a last-writer-wins CRDT stored per user. Sync runs on app
foreground and every 15 minutes in background. A conflicting edit made offline on
two devices resolves to the most recent timestamp at next sync.

## Limits
Watchlists cap at 125 coins. The cap is enforced client-side and revalidated
server-side; exceeding entries are trimmed oldest-first, silently.

## Support notes
"My coin disappeared from my list" is almost always the trim rule or a merge losing
an offline edit. This has nothing to do with alert delivery or notification quotas.
