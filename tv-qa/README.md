# FilmKio TV QA 0.1.0 — catalog connectivity probe
Independent native Android app; no changes to the existing site. Package: io.github.davoodmehraban89.filmkiotvqa. Android 6+ (API 23), target 35, landscape, TV and normal launcher entries, D-pad list and buttons. No local activation/license gate. This does not bypass any upstream authentication, subscription, DRM or authorization.

## Data contract
Configure the full authorized HTTPS read-only catalog endpoint from the app. No endpoint is bundled because the upstream API is unverified. No credentials in the URL. No sample titles are presented as live. The endpoint must return a JSON array, or an object with an items or data array. Each item must have id/external_id and title_fa/title/name; optional year/release_year, type/kind, updated_at/updatedAt, overview/description/synopsis. The first page is shown; the API should sort newest first for this test. Pagination, poster loading, playback, accounts, episode-level display, server-side sync, and authentication integration are outside this first probe. This is a new client, not the original app or a replacement for the R2 backend.

## Acceptance test
1. Install the signed QA APK on an Android TV/box, launch from apps, navigate with D-pad.
2. Enter authorized staging/read-only catalog URL. Confirm successful status, count and a known title/ID.
3. Add a unique test title in the original authorized content management system; verify it is returned on the endpoint's first page. Do not edit production just to test without approval.
4. Refresh manually or wait up to 60 seconds while app is foregrounded (plus request time and source propagation). Confirm the new ID appears and change status is reported. Edit a title and repeat.
5. Disconnect network: last successful in-memory data is retained and marked stale. Reconnect and verify recovery. Restart: fresh fetch required.
6. HTTP 401/403 is shown as an error; integrate authorized authentication rather than bypass it.
7. Record device model, Android version, API source, timestamps, expected/observed IDs and screenshots. No live sync or device test is claimed until these pass.

## Build
Run `bash tv-qa/build.sh` with Android SDK platform 35, build-tools 35.0.0, JDK 17, zip. APK output: `tv-qa/out/FilmKio-TV-QA.apk`. Build signs with a newly generated debug key unless an existing local key is present. Do not distribute as a production release; CI builds may require uninstalling an earlier QA build if signatures differ. The app does not write to the source database.
