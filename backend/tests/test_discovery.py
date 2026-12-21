from app.models.discovery import RawDiscoveryItem
from app.models.product import Product, ProductSource
from app.providers.base import DiscoverySearchResult, ProviderError

RUN = "/api/v1/discovery/run"


def test_etl_run_loads_new_phones(client, fake_providers, db_session):
    run = client.post(RUN, json={"max_results": 3}).json()

    assert run["status"] == "COMPLETED"
    assert run["sources_searched"] == 3
    assert run["extracted_count"] == 2
    assert run["new_products_created"] == 2
    assert run["skipped_count"] == 1  # the roundup article is not one smartphone
    assert run["failed_count"] == 0

    nothing = db_session.query(Product).filter_by(normalized_name="nothing-3").one()
    assert nothing.discovery_source == "AUTOMATED"
    assert str(nothing.variants[0].launch_price) == "49999.00"  # "Rs. 49,999" parsed by the schema
    assert db_session.query(Product).filter_by(brand="Xiaomi", model_name="15 Ultra").count() == 1


def test_all_results_go_to_gemini_in_one_batch(client, fake_providers):
    client.post(RUN, json={"max_results": 3})
    assert len(fake_providers.extractor.calls) == 1
    assert len(fake_providers.extractor.calls[0]) == 3


def test_rerun_skips_known_urls_without_calling_gemini(client, fake_providers):
    client.post(RUN, json={"max_results": 2})
    fake_providers.extractor.calls.clear()

    run2 = client.post(RUN, json={"max_results": 2}).json()
    assert run2["status"] == "COMPLETED"
    assert run2["new_products_created"] == 0
    assert run2["skipped_count"] == 2
    assert fake_providers.extractor.calls == []

    assert len(client.get("/api/v1/discovery/runs").json()) == 2


def test_new_url_for_known_phone_is_a_duplicate(client, fake_providers, db_session):
    client.post(RUN, json={"max_results": 1})

    other_url = "https://androidcentral.com/nothing-phone-3-review"
    fake_providers.extractor.specs[other_url] = {"brand": "Nothing Tech", "model_name": "Phone (3) 5G"}
    fake_providers.search.results = [DiscoverySearchResult(url=other_url, title="Review", snippet="...")]
    run = client.post(RUN, json={"max_results": 1}).json()

    assert run["duplicates_detected"] == 1
    assert run["new_products_created"] == 0
    product = db_session.query(Product).filter_by(normalized_name="nothing-3").one()
    assert {s.source_url for s in product.sources} == {"https://gsmarena.com/nothing_phone_3", other_url}


def test_extractor_outage_fails_the_run_but_keeps_staged_items(client, fake_providers, db_session):
    fake_providers.extractor.error = ProviderError("GEMINI_API_KEY is not set")
    run = client.post(RUN, json={"max_results": 2}).json()

    assert run["status"] == "FAILED"
    assert "GEMINI_API_KEY" in run["error_log"]
    assert run["failed_count"] == 2
    assert db_session.query(Product).filter_by(discovery_source="AUTOMATED").count() == 0
    staged = db_session.query(RawDiscoveryItem).filter_by(run_id=run["id"]).all()
    assert len(staged) == 2 and all(i.snippet for i in staged)  # raw data kept for a retry


def test_one_bad_record_does_not_block_the_others(client, fake_providers, db_session, monkeypatch):
    from app.pipeline import load as load_module
    real_add = load_module.ProductService.add_product

    def flaky_add(db, brand, model_name, **kw):
        if brand == "Nothing":
            raise ValueError("boom")
        return real_add(db, brand, model_name, **kw)

    monkeypatch.setattr(load_module.ProductService, "add_product", staticmethod(flaky_add))
    run = client.post(RUN, json={"max_results": 2}).json()

    assert run["status"] == "COMPLETED"
    assert run["new_products_created"] == 1
    assert run["failed_count"] == 1
    assert db_session.query(ProductSource).count() == 1


def test_missing_search_key_fails_cleanly(client, fake_providers):
    from app.providers.tavily_provider import TavilyProvider
    search = TavilyProvider()
    search.api_key = ""  # real provider, no key: must fail before any network call
    fake_providers.search = search

    run = client.post(RUN, json={"max_results": 1}).json()
    assert run["status"] == "FAILED"
    assert "TAVILY_API_KEY" in run["error_log"]
