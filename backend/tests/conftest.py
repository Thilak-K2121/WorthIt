import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.core.database import Base
from app.api.deps import get_db
from app.models.issue import IssueCategory
from app.main import app

@pytest.fixture(scope="function")
def test_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    
    # Pre-seed categories
    session = TestingSessionLocal()
    categories = [
        ("battery", "Battery Degradation & Life", "Fast draining, capacity reduction"),
        ("heating", "Thermal / Heating", "Excessive heat"),
        ("display", "Display & Touch", "Green lines, tint"),
        ("camera", "Camera & Optics", "Lens fogging"),
        ("charging", "Charging & Port", "Slow charging"),
        ("software", "Software & UI Bugs", "App crashes"),
        ("performance", "Performance Degradation", "Throttling"),
        ("connectivity", "Connectivity & Network", "5G/Wi-Fi drops"),
        ("build", "Build & Physical Durability", "Frame chipping"),
        ("speaker_mic", "Speaker & Microphone", "Muffled earpiece"),
        ("other", "Other / Miscellaneous", "Other")
    ]
    for slug, name, desc in categories:
        cat = IssueCategory(slug=slug, display_name=name)
        session.add(cat)
    session.commit()
    session.close()

    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)

@pytest.fixture(scope="function")
def db_session(test_db):
    session = test_db()
    try:
        yield session
    finally:
        session.close()

@pytest.fixture(scope="function")
def client(test_db):
    def override_get_db():
        db = test_db()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


# ------------------------------------------------------------------------------
# Fake discovery providers: the ETL pipeline never calls Tavily or Gemini in tests
# ------------------------------------------------------------------------------
from app.providers.base import DiscoveryProvider, DiscoverySearchResult, ExtractorProvider
from app.schemas.discovery import ExtractedPhoneSpec

FAKE_RESULTS = [
    DiscoverySearchResult(
        url="https://gsmarena.com/nothing_phone_3",
        title="Nothing Phone (3) launched with Snapdragon 8s Gen 3",
        snippet="Nothing Phone (3): 12GB RAM, 256GB storage, starting at Rs. 49,999 in India.",
    ),
    DiscoverySearchResult(
        url="https://gadgets360.com/xiaomi-15-ultra",
        title="Xiaomi 15 Ultra global launch",
        snippet="Xiaomi 15 Ultra with Snapdragon 8 Gen 4, 16GB RAM, 512GB storage.",
    ),
    DiscoverySearchResult(
        url="https://theverge.com/best-phones-roundup",
        title="The best phones of the year",
        snippet="A roundup of many phones, not one specific device.",
    ),
]

FAKE_SPECS = {
    "https://gsmarena.com/nothing_phone_3": {
        "brand": "Nothing", "model_name": "Phone (3)",
        "variants": [{"ram": "12GB", "storage": "256GB", "chipset": "Snapdragon 8s Gen 3", "launch_price": "Rs. 49,999"}],
    },
    "https://gadgets360.com/xiaomi-15-ultra": {
        "brand": "xiaomi", "model_name": "15 Ultra",
        "variants": [{"ram": "16GB", "storage": "512GB", "chipset": "Snapdragon 8 Gen 4", "launch_price": 89999}],
    },
}


class FakeSearch(DiscoveryProvider):
    def __init__(self):
        self.results = list(FAKE_RESULTS)

    async def search_smartphone_launches(self, query, max_results=5):
        return self.results[:max_results]


class FakeExtractor(ExtractorProvider):
    def __init__(self):
        self.specs = dict(FAKE_SPECS)
        self.calls = []       # one entry (list of URLs) per extract_batch call
        self.error = None     # set to an Exception to simulate Gemini being down

    async def extract_batch(self, results):
        self.calls.append([r.url for r in results])
        if self.error:
            raise self.error
        return [
            ExtractedPhoneSpec(**self.specs[r.url], source_url=r.url) if r.url in self.specs else None
            for r in results
        ]


@pytest.fixture(autouse=True)
def fake_providers(monkeypatch):
    """Patches the ETL's default providers; tests can tweak .search / .extractor."""
    import app.pipeline.etl as etl

    class Providers:
        search = FakeSearch()
        extractor = FakeExtractor()

    monkeypatch.setattr(etl, "TavilyProvider", lambda: Providers.search)
    monkeypatch.setattr(etl, "GeminiExtractor", lambda: Providers.extractor)
    return Providers
