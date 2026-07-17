# Price Feed Ingestion — Engineering Notes (rev 39)

## Overview
Ingests live prices from 7 upstream exchanges and publishes the blended price every
5 seconds. Every price-consuming feature (trading, alerts, portfolio) reads from
this feed; this document covers only the feed itself.

## Blending
Outlier quotes more than 7% from the median are discarded. If fewer than
3 sources are healthy, the feed enters degraded mode and publishes the last
good blend with a staleness flag — consumers decide their own degraded behavior.

## Staleness contract
The feed guarantees a fresh blend every 5 seconds under normal operation and
never serves a price older than 60 seconds without the staleness flag set.
Downstream feature SLAs (alerting, trading) are those features' own responsibility.

## On-call
`pricefeed.stale_seconds` pages at > 60. Restarting the blender is safe: it
is stateless and re-subscribes to all upstreams in under 29 seconds.
