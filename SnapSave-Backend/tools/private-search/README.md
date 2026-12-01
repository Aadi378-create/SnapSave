# Private SearXNG search for SnapSave

This adds automatic retailer URL discovery in Python. It is a local metasearch service, not a local copy of retailer catalogues. SearXNG asks its configured upstream search engines for indexed results; those engines can still be unavailable or challenge requests.

The service is **prepared, not running on the inspected Windows PC**: Docker and WSL are not installed. The Python client/protocol/extraction tests pass using fixtures. No live SearXNG search success or live retailer-price success is claimed.

## Start once the container runtime is available

Use an official Docker Desktop installation with the Linux container engine and Compose running. This preparation script does not install Docker/WSL, change Windows features, require a reboot, or open a firewall port. From the SnapSave repository root:

```powershell
.venv/Scripts/python.exe SnapSave-Backend/tools/private-search/prepare.py --start
.venv/Scripts/python.exe SnapSave-Backend/check_search.py
```

The script prepares `/.private-backups/private-search/` (ignored by Git), generates a random 256-bit instance secret there, and preserves existing settings/secret on repeat runs. It copies the tracked Compose/settings templates into that private runtime folder. Starting the container pulls the official SearXNG image pinned to the manifest digest verified on 1 December 2026. No Docker socket, project source, browser profile or SnapSave database is mounted into the container. Only its own settings/cache directories are mounted.

The published port is **127.0.0.1:8088**, not a public listener. SearXNG listens on 8080 inside its container, with one worker, 512 MB memory and a one-CPU limit. The instance limiter is disabled for this private loopback-only configuration; it is not suitable for public hosting. No reverse proxy/public domain has been configured.

`--status` reports Docker readiness without modifying setup files. `prepare.py` without `--start` prepares files and reports readiness; it does not start a service. A successful `docker compose up` only confirms the start command, so run the JSON probe afterwards. The generated runtime configuration is preserved; future template changes require an explicit review/update of that copy.

## Enable automatic discovery after the probe works

The JSON probe must return `ready: true` with actual supported retailer links. A 200 JSON response with no retailer results is not considered ready. If engines are blocked, leave discovery off and examine the reported diagnostics; no alternate-instance rotation, CAPTCHA solving or retry loop is used.

Edit the existing private backend `.env`:

```dotenv
ENABLE_SEARCH_DISCOVERY=true
SEARXNG_URL=http://127.0.0.1:8088/search
RESEARCH_PROVIDER=core.autonomous_research:research
```

The existing `ENABLE_LIVE_RESEARCH`, `AUTO_RESEARCH_NEW_ORDERS`, `AUTONOMOUS_ORDER_RESEARCH` flags and administrator AI switch must also be enabled for order-triggered research. Restart the backend to load configuration. **This implementation has not changed that private `.env` or activated discovery.** Once enabled, the worker searches on order receipt automatically; it does not require exporting or importing JSON for each order.

An optional standalone research check for the previously authorized research area is:

```powershell
.venv/Scripts/python.exe SnapSave-Backend/check_search.py --research --postal-code 382421
```

This attempts permitted retailer reads as well as discovery and prints separate `search_ready`, `retailer_candidates_found`, `prices_verified` fields plus the evidence draft. Exit code 2 means search is unavailable/has no links; exit code 3 means links were found but retailer extraction produced no candidates. Even exit code 0 means evidence candidates, not verified local prices. The default product is a generic milk query, never a real customer address. Its JSON retains `verified: false`: result links alone do not validate a payable basket.

## Data path

1. Validate a product query and send its product words plus retailer-domain search filters to the private `/search` endpoint using `format=json`.
2. Accept only supported HTTPS retailer URLs. Reject arbitrary hosts, loopback result URLs, credentials, redirects out of the endpoint, malformed JSON and excessive responses.
3. Prioritize discovered retailer URLs ahead of fixed category URLs, for up to three URLs per configured store.
4. Fetch with the existing robots-aware, bounded HTTP client; parse product-scoped markup using Beautiful Soup; match the requested name/pack.
5. Store direct page observations separately from search-index snippets. Indexed snippets have retrieval timestamps but no inferred retailer observation time or numeric candidate price. They are labelled in the admin research panel.
6. Keep location/stock/checkout fees unverified until supported evidence exists. A blocked/incomplete result follows the current human-takeover path; it cannot silently become a customer quote.

The search call supplies only the product-name field, with no separate postcode/address/identity/token/cookie fields. It rejects obvious URLs, emails, contiguous or spaced phone numbers and standalone six-digit postcodes. This is not a complete address detector: arbitrary address prose entered as a product name could still be transmitted. Product fields must contain only product names because upstream search services see those words. The Python endpoint is numeric loopback HTTP only; it cannot be pointed at a public search server or cloud metadata address by a request.

One 100-item basket shares a **four-query search cap**, a **30-second soft elapsed budget** including retailer work, and the existing **12 retailer-request cap**. Each JSON search response is capped at 512 KB, inspected at most 50 results and retains at most 10 supported links. Only the first four distinct eligible product queries can trigger search; other products use configured fallback URLs. This bounded prototype does not guarantee discovery for all 100 distinct items. Identical queries reuse their per-job result; duplicate discovery URLs are removed from the persisted draft. There is no cross-customer search/snippet cache.

Search connect/read timeouts are 2/5 seconds, with a six-second streaming elapsed cap and the shared job deadline. A stalled read can run until its socket timeout after an elapsed deadline passes; this is not a hard realtime deadline. An unavailable search service is attempted once per job and uses the existing catalogue sources afterwards. It does not repeatedly retry 403/429 responses or select random public instances.

## Updating / stopping

Review a new official image digest and update the tracked Compose template intentionally; no floating `latest` pull is configured at runtime. Keep the private runtime copy consistent after review. To stop without deleting configuration or data:

```powershell
docker compose -f .private-backups/private-search/compose.yaml stop
```

## References

- [Official SearXNG JSON search API](https://docs.searxng.org/dev/search_api.html): JSON must be enabled in `search.formats`; many public instances disable it.
- [SearXNG container installation](https://docs.searxng.org/admin/installation-docker.html): official image and configuration/cache mounts.
- [Settings merge and engine selection](https://docs.searxng.org/admin/settings/settings.html): the prepared instance selects Bing and DuckDuckGo only and retains normal upstream suspension behavior.

These are discovery and integration tools. They do not create retailer access permission, an approved feed account or guaranteed fresh prices.
