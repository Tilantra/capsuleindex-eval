# Referral INR Payout — Engineering Notes (rev 23)

## Overview
Pays referral bonuses in INR to users' wallet balances. This is an internal wallet
credit — it never touches bank rails and has no relation to the withdrawal payout
path.

## Crediting rules
Bonuses post after the referred user completes their first trade, with a 21-day
anti-fraud hold. Credits are idempotent on (referrer_id, referred_id): a re-run of
the crediting job cannot double-pay. The bonus amount is fixed per campaign and
capped at 8000 INR per referrer per month.

## Clawback
Fraudulent referrals are clawed back by a compensating ledger entry within the hold
window; after the hold posts, bonuses are final. Clawback disputes go to the growth
team, never to payments on-call.

## Monitoring
`referral.credit_backlog` alerts at > 730 pending credits. The crediting job is
safe to re-run at any time.
