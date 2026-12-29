# Source connector R3.1 — upstream gate
Status: executable connector for an explicitly authorized feed, **not connected to FilmKio**. The official public repository only contains download-site assets. The publicly visible terms (section 6) prohibit extensive automated collection; robots.txt disallows /wp-json/ and admin paths. Do not scrape the catalog, discover private APIs, reuse login tokens, or fetch protected media.

## Required upstream contract
A feed URL approved by the operator for automated catalog synchronization; source identity; authorization reference and scoped bearer credential if required. The authorization reference is an operator attestation, not a cryptographic proof of permission. This code cannot validate permission by itself. Keep secrets in environment/secret storage, never commit them. No default live URL. A public catalog page, sitemap, APK, or release RSS is not this feed.

GET endpoint?cursor=0&limit=100, followed by GET endpoint?cursor=<last_revision>&limit=100&until=<first_head_revision>. HTTPS, JSON, no redirects. Source must provide complete event history from zero or a documented initial backfill as contiguous events. IDs stable and unique within source. Example response (synthetic only):
```json
{"schema_version":1,"source":"filmkio","stream_id":"staging-v1","from_revision":0,"head_revision":1,"revision":1,"has_more":false,"changes":[{"revision":1,"id":"demo-1","operation":"upsert","item":{"id":"demo-1","type":"movie","title":"Synthetic title","year":2026}}]}
```
Only title, ID, type, optional Persian title, year, updated_at and series/episode links are stored. No artwork/media URLs or account data. Deletion is an explicit event, never inferred from missing pages. Every page within one batch uses the same high-water mark. If the provider offers another documented API, implement an adapter only after reviewing its real contract. Stream reset, history gap, incomplete relationships, or source mismatch fail closed. There is no automatic cursor reset or destructive rebuild.

## Run locally (once provider approves and supplies URL)
```sh
export FILMKIO_FEED_URL='https://provider.example/approved/changes'
export FILMKIO_SOURCE_ID='filmkio'
export FILMKIO_AUTHORIZATION_REF='provider-approved-scope-reference'
# Inject FILMKIO_FEED_TOKEN from a secret manager if needed.
python3 source_sync.py --db staging.db
python3 source_sync.py --db staging.db --watch --interval 300
```
No real URL/credential is supplied in the repo. Watch is a foreground process, not a hosted service; do not start without permission. Polling latency is not real-time; a provider-authorized webhook or push stream would be needed for near-instant change notifications. Retry on temporary failures with backoff and numeric/date Retry-After; authorization rejection stops the process. Batches capped at 1000 pages and 64 MiB total; large initial feeds may require operator-approved smaller checkpoints/backfill. Event retention and authenticated gateway publishing are not implemented. Separate local SQLite staging database: no mutation to previous QA DB, R2 database or original provider. No mobile/UI phase work in this change.

## Test and evidence
`cd source-sync && python3 -m unittest -v`
Tests use synthetic contract responses and mock HTTP errors. They do not prove actual access to provider. Acceptance remains blocked until a real authorized endpoint returns valid data, an initial import is verified against the source, a newly added/edited/deleted title propagates with timestamps, and a real TV consumes the authorized gateway without synthetic data. Next work remains upstream integration only.

## Verified public references
- https://filmkio.run/terms/
- https://filmkio.run/robots.txt
- https://filmkio.run/faq/
- https://filmkio.run/contact/
- https://github.com/filmkio/filmkio.github.io
