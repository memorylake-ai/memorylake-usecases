# Bank submission limits (payouts-api)

Owner: Payouts team, Larkspur Pay. Last reviewed 2026-09-14.

payouts-api submits at most 40 payout files per hour to the partner bank. Files over the limit wait in the outbox until the next hour.
