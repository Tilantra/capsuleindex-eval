# Referral Reward Crediting — Engineering Notes (rev 442)

## Overview
This document describes the referral reward crediting subsystem owned by the growth team. It covers the
service architecture, latency budget, quota handling, caching strategy, failure modes,
and the on-call escalation path. It is unrelated to price-alert delivery.

## Architecture
The referral reward crediting service runs as a stateless worker pool behind the internal gateway. Requests
are sharded by tenant id. A background reconciler runs every 112 seconds to
reconcile state and emit metrics. Hot state is kept in a Redis cluster keyed by tenant.

## SLA and quota
The target p99 latency is 262 ms. Upstream provider quota for the growth
integration is 4094 requests per minute; when the quota is exhausted the worker
backs off with jitter and emits a quota-exhausted metric. Quota exhaustion here is degraded
service, not a delivery-SLA breach for price alerts.

## Data model
State is persisted in a document store with one record per tenant: id, status, attempts,
last_error, updated_at. A compound index on (tenant_id, updated_at) supports the sweeper.

## Failure modes
If Redis is unavailable the workers fall back to the document store at reduced throughput.
Stale tokens return a not-registered error and are pruned. Poison messages are dead-lettered
after 5 attempts.

## On-call
Page the growth on-call via the escalation policy. Step 1: check the worker dashboard.
Step 2: inspect the reconciler lag metric. Step 3: if lag exceeds threshold, scale the pool.
This runbook is specific to referral reward crediting and does not govern price-alert FCM delivery.
