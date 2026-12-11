# Live scraping check — 11 December 2026

The actual Python pipeline was tested at approximately **14:40 IST**, using the public product query **Amul Taaza milk 1 L** and the previously authorized research postcode **382421**. The check returned **zero product candidates and zero verified prices**. These were live requests, not mocked test responses.

| Source | Observed result |
|---|---|
| Private SearXNG | Connection timed out; Docker CLI/runtime remains unavailable |
| BigBasket | HTTP 403; no catalogue data accepted |
| Zepto | HTTP 202; no catalogue data accepted |
| Instamart | HTTP 202; no catalogue data accepted |
| Blinkit | HTTP 403; no catalogue data accepted |
| JioMart | Response exceeded the configured size/time budget |

The prepared SearXNG JSON-discovery path cannot be verified live until its private service can run. Installing/starting a supported Docker Linux-container runtime and then passing the JSON probe are the immediate prerequisites. A working search endpoint would demonstrate URL discovery; retailer extraction must then pass independently before claiming usable product data. Search snippets alone do not establish current local prices.

The application database, private environment and customer records were unchanged. No login, real address submission, cart, payment or order was performed. Requests stopped at policy/response failures without retrying through alternate sessions or bypassing challenges. These results apply to the configured sources and one representative product; they do not prove that every retailer page is inaccessible.

The existing 380-test result from the implementation pass remains a fixture-based code check; it is not a substitute for this live result. No source changes were made, so that suite was not rerun for this diagnostic-only pass. Sanitized observations are in `results.json`.

Reproduce from the repository root:

```powershell
.venv/Scripts/python.exe SnapSave-Backend/tools/private-search/prepare.py --status
.venv/Scripts/python.exe SnapSave-Backend/check_search.py
.venv/Scripts/python.exe SnapSave-Backend/check_search.py --research --postal-code 382421
```
