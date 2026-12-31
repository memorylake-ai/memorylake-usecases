# Postgres failover (ledger-db)

Owner: Data platform, Larkspur Pay. Last reviewed 2026-09-14.

If the ledger-db primary in us-east is unhealthy for more than 3 minutes, promote the standby replica named pg-east-2. Promotion needs approval from the on-call DBA.

After promotion, rebuild a new standby from the nightly snapshot.
