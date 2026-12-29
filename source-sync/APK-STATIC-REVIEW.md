# FilmKio TV 3.1 — static architecture review

Status: upstream access remains unverified. Read-only examination of user-supplied APK; no execution, installation, network replay, credential extraction or copy of proprietary implementation.

## Binary evidence
- SHA-256: `48e8f2fa8177750b3522ac0a61793fbf6272a8f3bb9148661d9b4606bcd13818`
- ZIP CRC check passed; publisher signature authenticity not independently verified.
- Manifest: package `com.filmkiotv`, version 3.1, versionCode 30100, minSdk 21, targetSdk 36, INTERNET, ACCESS_NETWORK_STATE, LEANBACK_LAUNCHER, usesCleartextTraffic=false, networkSecurityConfig present.
- Kotlin tooling metadata 2.1.20, Gradle 8.11.1, Android Gradle Plugin 8.7.2.
- Four DEX files; 916 class definitions under `com.filmkiotv` in classes3.dex including generated classes. OkHttp definitions in classes4.dex, AndroidX Media3 and Leanback definitions in classes.dex. These are architecture evidence, not proof of any external API contract.

## Relevant class/method names (static DEX symbol tables)
- `ApiBootstrapper`: `bootstrap`, `fetchBootstrapApiBases`, `loadApiBase`, `loadApiBaseHistory`, `fetchHome`, `fetchHomeWithRetry`, `loadHomeCache`, `saveHomeCache`.
- `nativescreen.net.FkApiClient`: `getClient`.
- `nativescreen.home.HomeParser`: `findWidgets`, `parseWidgets`, `parseItems`, `parseItem`.
- `LauncherProgramSync`, `LauncherRefreshJob`, `LauncherRefreshReceiver`, `SeriesEpisodesFragment`, `PlayerFragment`, `AccountResponseCache` exist.

## Interpretation and limitations
Named bootstrap methods suggest runtime API-base discovery/history and home caching. Exact control flow was not decompiled or executed. DEX string-table inspection did not identify a plain-text FilmKio/FilmMan service host in these DEX files. This is not a proof of absence from all resources, encoded configuration, or server responses. No public catalog feed contract, access scope, credential or working live endpoint established. No claim that launcher refresh is full-database sync or that the app uses webhooks.

## Consequence for our independent connector
Retain source identity, explicitly authorized endpoint configuration, request backoff, cursor validation, offline cache and fail-closed access checks. Adapt the existing source-sync implementation only to a provider-approved interface once the real contract is available. The uploaded binary is not published to this repo; no proprietary app code or embedded assets copied. Do not use a private internal endpoint or embedded secret to bypass access or perform prohibited bulk collection. The previous R3.1 synthetic tests remain distinct from live acceptance. See UPSTREAM-GATE.md.

## Follow-up bytecode and resource verification — 2026-12-29

Reopened the exact supplied APK locally, SHA-256 `48e8f2fa8177750b3522ac0a61793fbf6272a8f3bb9148661d9b4606bcd13818`. ZIP CRC passed for all 2,044 entries. Four DEX sizes: 8,718,592; 596; 9,274,340; 1,572,400 bytes. No native `.so` files; assets consist of fonts, loader SVG and baseline profiles. No API developer documentation in assets.

Read DEX method tables, class data and instruction boundaries; inspected invoked method names without publishing raw strings or proprietary implementation. In `ApiBootstrapper.fetchBootstrapApiBases`, references include OkHttp Request Builder `url`, `get`, `build`, client `newCall`, Call `execute`, Response `code`, `isSuccessful`, `body`, and ResponseBody `string`. This establishes a network request path, not its URL, response format, authorization or actual runtime success. `loadApiBase` invokes SharedPreferences `getString`; `loadApiBaseHistory` invokes preferences and JSON array methods. `fetchHomeWithRetry` invokes app methods; retry semantics not fully reconstructed. Network security XML contains base-config, trust-anchors and system certificates; no domain-config or pin-set in that resource. This does not exclude application-level TLS checks.

Public search found official download page, address locator and social channels, but no developer API reference. An address locator for normal user access is not a catalog API and does not authorize collection. No real API call, token extraction, authentication circumvention or integration completed. Maintain the existing upstream acceptance gate. No production changes or APK rebuild.
