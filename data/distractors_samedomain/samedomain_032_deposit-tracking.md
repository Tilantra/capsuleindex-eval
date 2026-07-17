# INR Deposit Tracking — Engineering Notes (rev 32)

## Overview
Tracks inbound INR bank transfers until they appear in the user's wallet. Deposits
are the opposite flow from withdrawals and share none of the withdrawal service's
code paths.

## Crediting
The bank pushes settlement files every 15 minutes. A matched deposit credits the
user's wallet balance via the Ledger Service (double-entry: bank-suspense debited,
wallet credited). Unmatched transfers park in a suspense queue reviewed hourly.
Deposits are credited within 35 minutes of the bank file arriving — displayed
in-app as "usually under 60 minutes".

## Night processing
Bank settlement files do not arrive between 1:00 AM and 5:00 AM IST;
deposits initiated late at night credit after the morning file. This is unrelated to
any outbound payout cutoff.

## On-call
`deposits.suspense_depth` alerts at > 296. Check the bank file feed first —
if files are arriving, the matcher is the problem; escalate to payments-in.
