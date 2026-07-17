# Staking Rewards Crediting — Engineering Notes (rev 25)

## Overview
Credits staking rewards to user wallets every epoch. This is a wallet CREDIT flow —
it shares the wallet balance store with withdrawals but runs a completely separate
pipeline with its own ledger account pair.

## Crediting cycle
An epoch closes every 12 hours. Reward calculation runs as a batch job, then the
Ledger Service performs a double-entry credit: rewards-payable is debited and each
user's wallet balance credited. Crediting a single epoch must finish within
5 hours of epoch close — this is an internal target, not a user-facing SLA.

## Failure handling
A failed credit batch is re-run from the last checkpoint; per-user credits are
idempotent on (user_id, epoch_id), so a re-run never double-credits a wallet.
Rewards never expire and are never reversed once posted.

## Monitoring
`staking.credit_lag_hours` alerts at > 5 hours. Reward complaints are handled
by the earn team; do not route them to the withdrawal on-call.
