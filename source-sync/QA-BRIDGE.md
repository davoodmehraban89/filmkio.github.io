# R3.2 — Source-to-TV QA bridge

This closes the missing handoff between the independent source connector and the existing Android QA change-feed contract. It does NOT connect to FilmKio. No APK modifications, deployment, provider requests, scraping, or proprietary API extraction.

- Source connector persists a complete validated batch and checkpoint in SQLite.
- Loopback read-only bridge serves events directly from that database; no second snapshot or loss of source revision.
- Existing Android QA delta format: schema_version, fixture, revision, next_cursor, has_more, changes. Live data is deliberately rejected by this bridge; only the reserved synthetic source and example endpoint are accepted.
- Conditional GET, invalid cursor detection, source identity check and rollback visibility are covered.
- Integration tests invoke the actual source-sync persistence code and actual local HTTP bridge. An independent Python consumer checks the TV QA protocol. The upstream transport is a synthetic injected feed; this is not an Android device test or a live provider test.
- A scale test uses 18,000 synthetic titles and checks 180 pages, followed by add/edit/delete changes. No real titles are included.
- Loopback HTTP is for tests only. Existing APK requires HTTPS and the fixture marker; it cannot directly consume this local HTTP server. Do not expose this service.

Run: `cd source-sync && python3 -m unittest -v`.

Remaining release gate: provider-approved documented API/feed, real data reconciliation, authorized publishing contract (distinct from QA fixture), authenticated HTTPS deployment and real TV test. Prioritize upstream access; no UI/player work.
