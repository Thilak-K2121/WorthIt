<div align="center">

# 📱 WorthIt

### Long-term smartphone ownership intelligence

*What actually happens after 3, 6, 12 and 24 months with a phone?*

![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-5-646CFF?logo=vite&logoColor=white)
![Tailwind](https://img.shields.io/badge/Tailwind-3-06B6D4?logo=tailwindcss&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.12-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-4169E1?logo=postgresql&logoColor=white)
![Gemini](https://img.shields.io/badge/AI-Gemini%20%2B%20Tavily-8E75B2)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)

**[Live API docs](https://worthit-backend-v4ob.onrender.com/api/v1/docs)**

</div>

---

## 📖 Contents

- [Why WorthIt](#-why-worthit)
- [Features](#-features)
- [Architecture](#-architecture)
- [AI Discovery Pipeline](#-ai-discovery-pipeline)
- [Response Caching](#-response-caching)
- [Tech Stack](#-tech-stack)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [Environment Variables](#-environment-variables)
- [API Overview](#-api-overview)
- [Deployment](#-deployment)
- [Documentation](#-documentation)

---

## 💡 Why WorthIt

Most reviews are written in the first week, when every phone is fast and every battery is healthy. What buyers really want to know is:

- 🔋 Does the battery fall apart after a year?
- 🐞 Did updates make it slower or buggier?
- 🔧 What does a screen or battery repair really cost?
- 🔁 Would owners buy it again, knowing what they know now?

WorthIt collects **longitudinal** reviews: the same owner reports at 3, 6, 12 and 24 months. Every score shows its sample size and a confidence tier, so one early review can't pass for a verdict.

---

## ✨ Features

### For buyers
- **Catalog** of 90+ phones across 16 brands, with search, brand filters and sorting by satisfaction or number of long-term owners.
- **Phone deep-dive:** category scores (battery, performance, software, camera), 12-month satisfaction, ownership timeline, issue breakdown, repair rate and median repair cost.
- **What owners actually paid:** average and median price paid, compared with the launch price of the *exact variant* each owner bought.
- **Confidence banner** on every phone (Very low → High), based on owner count and the number of owners at 12+ months.
- **Side-by-side comparison** of two phones, with auto-generated takeaways.

### For owners
- **Share Experience** wizard: pick a phone and variant, enter the price paid, rate it, and report issues and repairs.
- **Missing phone?** Suggest a model. Duplicates are detected automatically.

### For admins *(protected by an admin key)*
- **AI discovery:** Tavily web search → batched Gemini extraction → deduplication → catalog.
- **Catalog Manager:** add phones by hand, rename any entry and delete wrong ones.
- **Suggestion queue:** correct a user's brand, model or variant *before* approving it.
- **Cache panel:** hit/miss ratio, memory used, one-click flush.

---

## 🏗 Architecture

<p align="center">
  <img src="docs/images/architecture.svg" alt="WorthIt system architecture" width="850">
</p>

**Request flow**
1. Every page calls the backend through one client, `frontend/src/services/api.js`.
2. FastAPI stamps the server processing time on each response (`X-Process-Time-Ms`). Admin routes also check the `X-Admin-Key` header.
3. Read endpoints check the **response cache** first. A hit returns the stored JSON without touching the database.
4. On a miss, the endpoint calls its **service** (each `X.py` endpoint has an `X_service.py`), which queries PostgreSQL. The result is then cached.
5. Any write clears the cache, so the next read is always fresh.

Not sure which backend file a page uses? See [docs/frontend-backend-map.md](docs/frontend-backend-map.md).

---

## 🤖 AI Discovery Pipeline

New phones reach the catalog through a staged ETL pipeline in `backend/app/pipeline/`.

| Stage | File | What happens |
|---|---|---|
| **Extract** | `extract.py` | Tavily search. Every result is staged, and URLs the catalog already cites are skipped. |
| **Transform** | `transform.py` | Results go to Gemini in batches of 8, up to 3 batches in parallel. Pydantic validates each result and parses prices (`"Rs. 49,999"` → `49999`). |
| **Load** | `load.py` | Deduplication: a known phone just gets a new source, a new phone is added. Each item is its own transaction, so one bad item doesn't stop the rest. |

`etl.py` runs the stages, times each one, and records the run with its counters and error log. Five search results now take a **single** Gemini call, and re-running the same query costs almost nothing.

---

## ⚡ Response Caching

Read-heavy endpoints use a read-through cache that stores the **final JSON bytes**. A hit skips SQL, ORM work and serialization.

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI
    participant K as Cache
    participant DB as PostgreSQL

    C->>API: GET /products/{id}/insights
    API->>K: get(key)
    alt hit
        K-->>API: JSON bytes
        API-->>C: 200 · X-Cache: HIT
    else miss
        API->>DB: SQL aggregations
        DB-->>API: rows
        API->>K: set(key, JSON, TTL)
        API-->>C: 200 · X-Cache: MISS
    end
    C->>API: POST /ownerships (any write)
    API->>K: invalidate all
```

| Mechanism | Purpose |
|---|---|
| **Write invalidation** | Readers never see stale aggregates |
| **TTL** (default 600 s) | Safety net. Expired entries are dropped on read |
| **LRU eviction** (default 64 MB) | Caps memory by bytes |
| **Pluggable backend** | In-memory by default, or Redis via `REDIS_URL` |

**Measured** with `backend/scripts/benchmark_cache.py`: cache hits take **about 1 ms** on the server. Product detail went from **67 ms → 0.9 ms** and compare from **33 ms → 1.0 ms**. This was a local run, so a remote database gains even more.

---

## 🧰 Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18, Vite 5, React Router 6, Tailwind CSS, Lucide icons |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Uvicorn |
| **Database** | PostgreSQL (Supabase), with SQLite for zero-config local runs |
| **Caching** | In-process LRU + TTL cache, optional Redis |
| **AI / Data** | Tavily Search API, Google Gemini API |
| **DevOps** | Docker, Docker Compose, Render |

---

## 📁 Project Structure

```
WorthIt/
├── backend/
│   ├── app/
│   │   ├── main.py              # App entry: lifespan, CORS, timing middleware
│   │   ├── api/
│   │   │   ├── deps.py          # DB session, admin-key guard
│   │   │   └── v1/endpoints/    # products, insights, compare, experiences,
│   │   │                        # ownerships, suggestions, discovery, admin
│   │   ├── services/            # one service per endpoint (X.py → X_service.py)
│   │   ├── pipeline/            # discovery ETL: extract, transform, load, etl
│   │   ├── providers/           # Tavily search, Gemini batch extraction
│   │   ├── core/                # config, database, cache, schema cleanup
│   │   ├── models/              # SQLAlchemy tables
│   │   ├── schemas/             # Pydantic request/response models
│   │   └── seed/                # catalog and demo data
│   ├── scripts/                 # cache benchmark, column cleanup
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── pages/               # Home, ProductList, ProductDetail, Compare,
│       │                        # SubmitExperience, SuggestProduct, AdminDiscovery
│       ├── components/          # product/, forms/, admin/, compare/, common/
│       └── services/api.js      # all backend calls
├── docs/                        # architecture, database, API, discovery, file map
└── docker-compose.yml
```

---

## 🚀 Getting Started

**Prerequisites:** Python 3.12+ and Node.js 18+. Docker and a PostgreSQL database are optional: without a database, the backend uses SQLite.

### 1. Backend

```bash
cd backend
python -m venv venv
# Windows: .\venv\Scripts\activate    macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # then fill in the values
uvicorn app.main:app --reload --port 8000
```

On startup the app creates its tables and seeds the phone catalog. To add demo owners and reviews too, run `python -m app.seed.seed_data` once.

- Swagger UI: http://127.0.0.1:8000/api/v1/docs
- Health check: http://127.0.0.1:8000/health

### 2. Frontend

```bash
cd frontend
npm install
echo "VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1" > .env
npm run dev
```

The app runs at http://localhost:5173.

### 3. Or with Docker Compose

Runs Postgres, Redis and the backend together:

```bash
docker compose up --build
```

---

## 🔐 Environment Variables

**Backend** (`backend/.env`)

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | prod | PostgreSQL URL. Defaults to local SQLite |
| `ADMIN_API_KEY` | prod | Secret for admin actions. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ENVIRONMENT` | — | With `production`, admin routes refuse all requests when `ADMIN_API_KEY` is unset |
| `TAVILY_API_KEY` | discovery | Tavily web search |
| `GEMINI_API_KEY` | discovery | Gemini extraction |
| `CACHE_BACKEND` | — | `auto` (default), `memory`, `redis` or `off` |
| `CACHE_TTL_SECONDS` | — | Cache entry lifetime, default `600` |
| `CACHE_MAX_MB` | — | RAM budget for the memory cache, default `64` |
| `REDIS_URL` | — | Set it to use Redis instead of RAM |
| `CORS_ORIGINS` | — | Comma-separated allowed origins, or `*` |

**Frontend** (`frontend/.env`)

| Variable | Description |
|---|---|
| `VITE_API_BASE_URL` | Backend base URL, e.g. `https://<your-backend>.onrender.com/api/v1` |

> Never commit `.env` files. They are already in `.gitignore`.

---

## 🔌 API Overview

Base path: `/api/v1`. Interactive docs are at `/api/v1/docs`.

| Method | Route | Description | Cached |
|---|---|---|:-:|
| GET | `/products` | Catalog with search, brand filter, sorting, pagination | ✓ |
| GET | `/products/brands` | Distinct brands | ✓ |
| GET | `/products/{id}` | Phone details and variants | ✓ |
| GET | `/products/{id}/insights` | Scores, confidence, issues, repairs, price paid | ✓ |
| GET | `/products/{id}/experiences` | Owner reviews, filterable by months owned | ✓ |
| GET | `/products/compare?product_a=&product_b=` | Side-by-side comparison | ✓ |
| POST | `/ownerships` | Register ownership with a first review | |
| POST | `/ownerships/{id}/reports` | Add a follow-up review | |
| POST | `/product-suggestions` | Suggest a missing phone | |
| POST | `/product-suggestions/{id}/review` | 🔒 Approve (with edits), reject or mark duplicate | |
| POST | `/discovery/run` | 🔒 Run the AI discovery pipeline | |
| GET | `/discovery/runs` · `/discovery/runs/{id}` | Discovery run history and details | |
| POST | `/admin/products` | 🔒 Add a phone | |
| PATCH | `/admin/products/{id}` | 🔒 Rename a phone | |
| DELETE | `/admin/products/{id}` | 🔒 Delete a phone | |
| GET / POST | `/admin/cache/stats` · `/admin/cache/flush` | 🔒 Cache stats / flush | |

🔒 = requires the `X-Admin-Key` header.

---

## ☁️ Deployment

| Part | Platform |
|---|---|
| Frontend | Render **Static Site** (`npm run build`, publish `dist/`) |
| Backend | Render **Web Service** from `backend/Dockerfile` |
| Database | Supabase PostgreSQL |

1. Create a Supabase project and copy its connection string.
2. Deploy the backend with `DATABASE_URL`, `ADMIN_API_KEY`, `ENVIRONMENT=production` and, optionally, the AI keys.
3. Deploy the frontend with `VITE_API_BASE_URL` pointing at the backend.
4. Check that `/health` returns `"status": "healthy"`.

> **Tip:** Put the backend in the same region as the database. Render's free tier sleeps after about 15 minutes idle, so an uptime pinger on `/health` avoids cold starts.

The step-by-step guide is in [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md).

---

## 📚 Documentation

| Doc | Contents |
|---|---|
| [docs/frontend-backend-map.md](docs/frontend-backend-map.md) | Which page calls which endpoint and service |
| [docs/architecture.md](docs/architecture.md) | Architecture details |
| [docs/database.md](docs/database.md) | Database schema |
| [docs/api.md](docs/api.md) | REST API specification |
| [docs/product-discovery.md](docs/product-discovery.md) | AI discovery pipeline |
| [CHANGELOG.html](CHANGELOG.html) | Release notes and benchmarks |
