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
