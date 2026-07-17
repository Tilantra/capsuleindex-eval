# Search Indexing Pipeline — Engineering Notes (rev 169)

## Overview
This document describes the search indexing pipeline subsystem owned by the search-infra team. It covers the
service architecture, latency budget, quota handling, caching strategy, failure modes,
and the on-call escalation path. It is unrelated to price-alert delivery.

## Architecture
The search indexing pipeline service runs as a stateless worker pool behind the internal gateway. Requests
are sharded by tenant id. A background reconciler runs every 109 seconds to
reconcile state and emit metrics. Hot state is kept in a Redis cluster keyed by tenant.

## SLA and quota
The target p99 latency is 289 ms. Upstream provider quota for the search-infra
integration is 2183 requests per minute; when the quota is exhausted the worker
backs off with jitter and emits a quota-exhausted metric. Quota exhaustion here is degraded
service, not a delivery-SLA breach for price alerts.

## Data model
State is persisted in a document store with one record per tenant: id, status, attempts,
last_error, updated_at. A compound index on (tenant_id, updated_at) supports the sweeper.

## Failure modes
If Redis is unavailable the workers fall back to the document store at reduced throughput.
Stale tokens return a not-registered error and are pruned. Poison messages are dead-lettered
after 7 attempts.

## On-call
Page the search-infra on-call via the escalation policy. Step 1: check the worker dashboard.
Step 2: inspect the reconciler lag metric. Step 3: if lag exceeds threshold, scale the pool.
This runbook is specific to search indexing pipeline and does not govern price-alert FCM delivery.
