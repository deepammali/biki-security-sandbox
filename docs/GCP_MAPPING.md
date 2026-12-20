# Mapping the sandbox to Google Cloud (Level 2 J)

This describes how the local controls would run on GCP. Nothing here is
deployed; the sandbox runs only on Docker locally.

| Sandbox piece | GCP equivalent | Notes |
|---|---|---|
| `api`, `frontend`, `worker` containers | Cloud Run services (worker as a Cloud Run job, or a service with min instances 1) | Same images; no public ingress for the worker |
| PostgreSQL 17 container | Cloud SQL for PostgreSQL 17, private IP only | Point-in-time recovery on; automated backups as a second layer |
| `biki_owner` / `biki_app` roles, `grants.sql` | Same roles inside Cloud SQL; the app's service account connects as `biki_app` only | Migrations run from a separate deploy job as owner |
| `.env` secrets (`AUDIT_HMAC_KEY`, `LOG_HMAC_KEY`, `BACKUP_KEY`, DB passwords) | Secret Manager, mounted per service; each service gets only its own secrets | `BACKUP_KEY` could become a Cloud KMS key (envelope encryption) |
| `tools/backup.py` encrypted dumps in `./backups` | Cloud Scheduler → Cloud Run job writing to a Cloud Storage bucket in a separate project | Bucket: versioning, retention lock (WORM), no delete for the app's account |
| External journal and audit checkpoints (`JOURNAL_DIR`) | Separate Cloud Storage bucket with object retention lock | Lives outside the database project, so losing the DB does not lose the journal |
| Restore into an isolated database | Restore to a new Cloud SQL instance in a recovery project, replay the journal, then switch traffic | Drill this quarterly; record the measured RTO |
| Same-origin `/api` proxy, strict CSP | External HTTPS load balancer with path routing to the two services; Cloud Armor for per-IP rate limits | In-memory limiter stays as the app-level control |
| Upload volume | Cloud Storage bucket, private, signed downloads with `Content-Disposition: attachment` | Content sniffing stays in the API |
| Structured, privacy-safe logs | Cloud Logging, short retention; log-based alerts on `security_events` | Detection rules (part I) could feed Security Command Center |
| Region | `asia-south1` (Mumbai) for Indian school data | DPDP data-locality expectations |

**RPO / RTO targets on GCP:** restrictive changes ≤ 1 minute (journal
export); everything else ≤ 5 minutes with Cloud SQL point-in-time recovery,
otherwise the backup interval. RTO is dominated by creating the new Cloud SQL
instance (minutes); journal replay itself took about 0.1 s in the drill.
