# Upstream integration gate — 2026-12-29

Status: BLOCKED pending provider-approved API/feed. Source connector contract tests: 12/12 passed, run [52449756298](https://github.com/davoodmehraban89/filmkio.github.io/actions/runs/52449756298). Synthetic tests do not establish live access.

## Evidence
- Official public repository `filmkio/filmkio.github.io`, main `4c67cbb43f296f02198a7e73856e75f57d66e2b7`: recursive tree and README reviewed; release/download site, not application or backend source. README explicitly states no API domain is included.
- Public repository `FarsroidClub/FilmKio`: two tiny Markdown files, no API or implementation.
- Official [app distribution](https://filmkio.run/app/), [FAQ](https://filmkio.run/faq/) and [contact](https://filmkio.run/contact/) checked. TV app version 3.1 requires a user account. No developer API contract published on reviewed pages. APK binary was not reverse engineered; a private endpoint or embedded credential would not establish permission.
- [Terms](https://filmkio.run/terms/) section 6 restricts extensive automated collection; `robots.txt` disallows `/wp-json/`.
- Official [support](https://filmkio.run/dashboard/support) requires authentication. The attempt to submit a developer inquiry in upstream GitHub Issues returned 403; nothing was sent. No verified support email found. Local issue creation also returned 410 (issues disabled); this document is the project record.

## Unsent request to provider
سلام. آیا رابط رسمی خواندنی یا feed مجاز برای همگام‌سازی متادیتای فیلم، سریال و قسمت‌ها در یک کلاینت مستقل Android TV وجود دارد؟ لطفاً مستندات، روش درخواست مجوز، محدوده استفاده، سقف نرخ درخواست و امکان incremental sync یا webhook را معرفی کنید. در مرحله نخست فقط داده‌های مجاز کاتالوگ مدنظر است؛ بدون دور زدن اشتراک یا دریافت فایل‌های محافظت‌شده. لطفاً رمز یا توکن خصوصی را در پاسخ عمومی قرار ندهید.

## Acceptance gate
- [ ] Obtain provider approval and documented read-only endpoint/scope.
- [ ] Store any scoped credential securely outside the public repository.
- [ ] Confirm an authorized response and stable source IDs; implement adapter to actual contract.
- [ ] Reconcile initial import and verify new/edited/deleted title propagation with timestamps.
- [ ] Verify authorized end-to-end catalog delivery to TV. Measure actual latency.

Do not start bulk crawling, protected API/credential extraction, playback bypass, or other app phase until this gate passes. No changes to main.