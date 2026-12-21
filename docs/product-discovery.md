# Product Discovery ETL Pipeline

The discovery pipeline adds newly released smartphones to the catalog on its own, without a person entering each phone. It keeps the source evidence for every phone and refuses duplicates. It is a staged **Extract, Transform, Load** pipeline in `backend/app/pipeline/`.

---

## 1. Stages

```
POST /api/v1/discovery/run  (admin key)
        │
        ▼
etl.py ── creates ProductDiscoveryRun (RUNNING), times each stage
        │
        ▼
EXTRACT   extract.py
  Tavily search → every result staged in raw_discovery_items
  URLs already cited in product_sources, or repeated in this search → SKIPPED
        │
        ▼
TRANSFORM transform.py
  Staged items sent to Gemini in batches of 8, up to 3 batches in parallel
  Gemini returns one JSON object per result (matched back by index)
  Pydantic validates it and parses prices ("Rs. 49,999" → 49999)
  Not a smartphone → SKIPPED · Gemini unavailable → that batch FAILED
        │
        ▼
LOAD      load.py   (one transaction per item)
  Deduplication → existing phone: attach ProductSource (duplicate)
               → new phone: ProductService.add_product + ProductSource
  Error on one item → only that item FAILED, the rest still load
        │
        ▼
Run finalised: COMPLETED / FAILED, counters, error_log
```

### Why it is fast
The old version made **one Gemini request per search result** and then waited 2 seconds after each. Five results meant five slow requests in a row plus 10 seconds of waiting. Now all results in a batch go into **one** request, batches run in parallel, and long article bodies are cut to 2,000 characters before they are sent. Five results take a single Gemini call. URLs the catalog already has are skipped before Gemini is called, so running the same query again costs almost nothing.

### Reliability
- **Model cascade with backoff:** each request tries `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite-preview`, then `gemini-3.5-flash`. If all three fail (429, 5xx, timeout), it waits 2 s, then 4 s, and tries again, up to 3 rounds.
- **No silent fake data:** if `TAVILY_API_KEY` or `GEMINI_API_KEY` is missing, or a provider is down, the run is marked `FAILED` with the reason in `error_log`.
- **Staged raw data:** `raw_discovery_items` keeps each result's URL, title, snippet, Gemini output and final status (`EXTRACTED → TRANSFORMED → LOADED`, or `SKIPPED` / `FAILED` with an `error`). A failed transform can be retried from this data without searching again.

---

## 2. Deterministic Deduplication Engine

Catalog identity comes from fixed normalization rules, not from the AI:

1. **Brand normalization:** canonical map for known aliases, e.g. `galaxy` → `Samsung`, `1+` / `one plus` → `OnePlus`, `mi` / `redmi` → `Xiaomi`, `nothing tech` → `Nothing`.
2. **Normalized key:** strips marketing noise (`5G`, `LTE`, `Global Version`, `Dual SIM`) and builds a lowercase hyphenated slug (`Samsung Galaxy S24 Ultra 5G` → `samsung-galaxy-s24-ultra`).
3. **Fuzzy token matching:** token-set Jaccard similarity (≥ 0.8) against phones of the same brand, which handles words in a different order.

---

## 3. Observability

Each `ProductDiscoveryRun` records `started_at`, `completed_at`, `status`, `sources_searched`, `extracted_count`, `duplicates_detected`, `new_products_created` and `error_log`. `skipped_count` and `failed_count` are derived from its staged items. The log line for each run shows how long each stage took, e.g. `extract 2.1s, transform 3.4s, load 0.2s`.

Every discovered product keeps its `product_sources` rows: the source URL and the raw extraction payload.

## 4. Tests

`tests/conftest.py` replaces Tavily and Gemini with in-memory fakes for every test, so the suite never spends API quota. `tests/test_gemini_provider.py` checks the real Gemini client's batching, index mapping and fallback logic against a fake HTTP transport.
