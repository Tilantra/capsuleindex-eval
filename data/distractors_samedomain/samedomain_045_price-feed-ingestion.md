# Price Feed Ingestion — Engineering Notes (rev 45)

## Overview
Ingests live prices from 5 upstream exchanges and publishes the blended price every
3 seconds. Every price-consuming feature (trading, alerts, portfolio) reads from
this feed; this document covers only the feed itself.

## Blending
Outlier quotes more than 3% from the median are discarded. If fewer than
3 sources are healthy, the feed enters degraded mode and publishes the last
good blend with a staleness flag — consumers decide their own degraded behavior.

## Staleness contract
The feed guarantees a fresh blend every 3 seconds under normal operation and
never serves a price older than 20 seconds without the staleness flag set.
Downstream feature SLAs (alerting, trading) are those features' own responsibility.

## On-call
`pricefeed.stale_seconds` pages at > 20. Restarting the blender is safe: it
is stateless and re-subscribes to all upstreams in under 15 seconds.
