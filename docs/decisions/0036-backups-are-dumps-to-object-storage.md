# 0036. Database backups are nightly dumps to Hetzner Object Storage

- Status: accepted
- Date: 2026-11-19

## Context

The plan asks for a tested backup restore. Staging's Postgres runs on the server (0035), and everything else there can be rebuilt from the ops repo: `kamal setup` recreates the containers, Let's Encrypt reissues certificates, and secrets live in the password manager. Hetzner's own Cloud Backups copy the whole disk daily into 7 slots. They don't guarantee consistency for a running server, leave out attached Volumes, are deleted with the server, and restore by wiping the server's disk. Hetzner Object Storage costs €6.49 a month (excluding VAT) per account, with 1 TB of storage and 1 TB of egress included, and offers object lock. A Storage Box (BX11, €3.20) is cheaper but has no S3.

## Decision

- A small accessory runs `pg_dump -Fc` every night into a Hetzner Object Storage bucket. Dumps are kept for 14 days and locked against deletion, so the server's credentials can write dumps but not delete them.
- A scheduled workflow in the ops repo tests the restore: it fetches the latest dump, restores it into a throwaway Postgres, runs `teimerr migrate` (which must change nothing) and checks row counts.
- Hetzner Cloud Backups stay off for staging. Recovering the server means rebuilding it from the ops repo, which 0.8 does once to prove it works.

## Consequences

- Staging can lose up to a day of data.
- A dump restores anywhere: a laptop, a newer Postgres major version, a managed provider. It is also how 0035's move works.
- Cloud needs point-in-time recovery: WAL archiving into the same bucket, or a managed provider. Hetzner Cloud Backups may come back there as a second layer for undoing a broken server, never as the database backup.
- The account's base fee also covers any bucket a later phase adds.
- Still to check: which S3 object-lock and lifecycle calls Hetzner's Object Storage implements.
