# Private search JSON integration — 1 December 2026

## Result

Prepared a private SearXNG container setup and implemented its Python JSON client inside SnapSave's existing autonomous research provider. Product-name searches can discover retailer URLs, which then go through the existing robots-aware HTTP fetch, Beautiful Soup extraction and exact-product/pack matching. Search snippets are separate labelled discovery records and cannot set an order price.

**Live private search is not running or verified on this PC.** Readiness inspection found no Docker CLI/container runtime and no installed WSL. The local `/search` probe failed to connect. No Docker/WSL installation, OS-feature change, firewall exception, account signup or retailer order was performed. Setup files and a generated instance secret were prepared under ignored `/.private-backups/private-search/`; the secret is not in Git. Discovery remains disabled and the existing private backend `.env` was not changed.

The targeted protocol/extraction tests use synthetic JSON and retailer responses, not an actual SearXNG container. Their success must not be read as live provider availability.

## Implemented path

1. When `ENABLE_SEARCH_DISCOVERY=true`, the existing `core.autonomous_research:research` provider uses `SearchCatalogClient`.
2. For each eligible product, `SearxNGClient` requests the private numeric-loopback `/search` endpoint with `format=json`, a product-name query and supported retailer-domain filters. Only four distinct eligible queries are allowed across the full 100-item job; identical queries reuse their per-job result.
3. Returned URLs are filtered to the project's supported HTTPS retailer origins. Third-party comparison sites, arbitrary URLs, restaurant results on Swiggy, credentials and loopback result URLs are excluded. Returned links do not get to define HTTP headers, proxy addresses or authentication.
4. Discovered URLs are prioritized ahead of the configured source URLs, with at most three URLs per configured store. The normal HTTP client still checks robots policies, redirects, content size, request count, crawl delay and elapsed budget. Failure to search falls back to existing sources, with a visible diagnostic.
5. Only product-scoped markup from a successful retailer response can create a catalogue candidate. Direct HTTP candidates now carry an observation timestamp for the fetched markup. Indexed snippets have `retrieved_at`, `evidence_type=search_index`, `index_age_known=false` and `price_verified=false`, with no numeric candidate price and no fabricated retailer observation time.
6. The admin research panel exposes search leads in an expandable section labelled **indexed pages, prices unverified**, using safe links and text-only rendering. Missing data does not mean out of stock. No payable quote, local stock, delivery fee or coverage is inferred from an index result.

The configured store allowlist remains unchanged. An indexed page on an unsupported/new retailer domain still needs a separate source review; discovery does not automatically expand it.

## Private deployment preparation

- Official `docker.io/searxng/searxng` image pinned to the registry manifest digest recorded in `readiness.json`; the digest was resolved during preparation rather than leaving a floating runtime `latest` tag.
- Host port **127.0.0.1:8088** maps to container port 8080. There is no public bind or proxy; Docker's internal `0.0.0.0` listener is confined by the host loopback port mapping.
- JSON and HTML formats enabled. Only Bing and DuckDuckGo engines selected, with ordinary upstream failure suspension retained. Self-hosting does not remove upstream search-engine challenges or dependencies.
- Random 256-bit secret generated once and preserved. Only private SearXNG settings/cache are mounted; no SnapSave source, database, Docker socket or browser profile is mounted.
- One worker, 512 MB memory, one CPU, bounded container logs, and no-new-privileges configured. These settings have been inspected statically; container startup/resource use was not measured because the runtime is absent.
- `prepare.py` is idempotent and preserves an operator's existing private configuration. `--status` is read-only. `--start` requires a responding Linux Docker engine and Compose; it does not install them.
- `check_search.py` distinguishes working JSON discovery, no results, usable retailer candidates and unverified prices. `--research` exits 3 when it found search links but retailer extraction produced no candidates; that state is not a successful live-pricing test.

Start/probe/enable instructions are in [the private search setup guide](../../../SnapSave-Backend/tools/private-search/README.md). Enabling order discovery is a one-time configuration step after the real JSON probe succeeds; it does not require a person to copy/import search results on each order.

## Request and data boundaries

Search shares the existing **30-second soft elapsed job budget** and **12 retailer-request budget**, with an additional **four-query cap**. Search responses are streamed and capped at 512 KB; at most 50 results are inspected and 10 supported links retained per query. A single JSON request also has 2/5-second connect/read timeouts and a six-second streaming elapsed cap. A stalled socket can take its read timeout to return after an elapsed deadline passes; this is not a hard realtime execution limit.

The request supplies only the product-name field; no separate postcode, street address, user/order ID, token or browser-cookie fields are supplied. Obvious emails, URLs, contiguous/spaced phone numbers and standalone six-digit postcodes are rejected before searching. This is not a general address-prose detector: product fields must contain product names, since arbitrary address text entered as a product name could still reach upstream engines. Environment proxies are disabled for local search requests, session headers/cookies are cleared, redirects are rejected, and exception bodies/URLs are not echoed in diagnostics.

Results and URLs are deduplicated; duplicate URLs for different queries do not inflate the persisted draft. Snippets are not promoted into the freshness/location-backed pricing proposal path. A retailer denial/challenge after successful discovery still stops extraction. There is no public-instance rotation or challenge bypass.

## Verification

- Focused tests: **57 passed** across the private-search and existing retailer-client tests before the final complete-suite run. The new private-search module contributes 39 cases.
- Tests cover malformed/non-JSON/oversized/403/429/redirect search responses; timeout sanitization; loopback endpoint restrictions; contact/postcode filtering; returned-URL allowlisting; deduplication; shared budgets across 100 items; partial upstream-engine failures; exact-pack mismatch; robots denial despite successful search; text-safe UI; idempotent private setup; and probe exit statuses/configuration restoration.
- Integration regression uses an indexed snippet advertising a synthetic ₹999 price and a separately fetched retailer Product/Offer response with ₹61. Only the latter becomes a candidate. Another order integration test denies every retailer fetch despite successful search and confirms `final_price=0`, no quote message, and explicit human handoff.
- Source verification parses 138 Python files, eight JavaScript scripts and hosting JSON. `git diff --check` passed.
- Final complete suite: **380 passed in 180.76 seconds**, without warnings; recorded in `full-tests.xml`. The probe now restores its temporary process setting after use, including in test/imported invocations.

The existing full suite uses disposable databases, Firebase fixtures and synthetic retailer data. No real customer record was seeded/reset or used in search tests.

## What this proves and what remains

A separate web-search check found indexed retailer pages, demonstrating that URL discovery can find pages beyond the app's fixed category links. It was performed through the assistant's search tool, **not the prepared SearXNG client**. Some indexed views disagreed on the same product URL, which reinforces the need to distinguish index excerpts from current location-specific prices. Those observations were not imported into SnapSave's price database.

The missing requirement for a genuine end-to-end private-search trial is a running Docker Linux-container runtime, followed by successful SearXNG JSON and permitted retailer extraction probes. There is no account/API key required by this prepared metasearch configuration, but upstream engines may still block automated requests. Exact local availability, checkout fees, pack choice and price freshness remain unresolved until supported retailer evidence exists.

Official sources checked:

- [SearXNG search API](https://docs.searxng.org/dev/search_api.html): JSON request format, engine query syntax and disabled-format failures.
- [SearXNG search settings](https://docs.searxng.org/admin/settings/settings_search.html): enabling JSON output.
- [Container installation](https://docs.searxng.org/admin/installation-docker.html): official image and persistent paths.
- [Settings and engine selection](https://docs.searxng.org/admin/settings/settings.html): defaults merge and `keep_only` configuration.

## Reproduce

```powershell
$env:PYTHONUTF8='1'
.venv/Scripts/python.exe -m pytest -q SnapSave-Backend/tests/test_private_search.py
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe SnapSave-Backend/tools/private-search/prepare.py --status
```

This is a prepared and tested Python integration, with live deployment status reported separately. It is not a claim that retailer restrictions or reliable automatic live pricing have been solved.
