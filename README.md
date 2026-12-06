# FinSight

FinSight is a full-stack fintech analytics platform. It generates a realistic synthetic card-transaction dataset, stores it in PostgreSQL, serves it through a FastAPI backend, and shows it in a React dashboard. Later milestones add a trained anomaly detection model with explanations for each flag.

![Transaction explorer](docs/images/explorer.png)

> **Status: Milestone 2 of 5.** The synthetic data pipeline, overview dashboard and transaction explorer work end to end. **No machine-learning model exists yet.** The dataset includes labelled anomalies so a model can be evaluated properly once it is built.

## Features

| Feature | Status |
| --- | --- |
| Synthetic transaction generator (personas, recurring bills, travel, labelled anomalies) | ✅ Done |
| PostgreSQL schema and loader, CSV export | ✅ Done |
| FastAPI: health, dataset summary, filtered/paginated transactions | ✅ Done |
| React overview dashboard (live data from the API) | ✅ Done |
| Transaction explorer: search, filters, sorting, pagination, detail drawer, CSV export | ✅ Done |
| Interactive analytics (Plotly) | ⏳ Milestone 3 |
| ML anomaly detection, evaluation and explanations | ⏳ Milestone 4 |
| Intelligence / reporting centre | ⏳ Milestone 5 |

![Overview dashboard](docs/images/overview.png)

## Architecture

```
┌────────────────────┐   /api/*    ┌─────────────────────┐   SQL   ┌──────────────┐
│ React + TS (Vite)  │ ──────────▶ │ FastAPI + Pydantic  │ ──────▶ │ PostgreSQL   │
│ frontend/          │   JSON      │ backend/app/        │         │ 16           │
└────────────────────┘             └─────────────────────┘         └──────────────┘
                                             ▲
                                             │ loads
                                  ┌─────────────────────────┐
                                  │ Synthetic generator     │
                                  │ backend/app/synthetic/  │──▶ CSV files
                                  └─────────────────────────┘
```

```
backend/
  app/
    main.py              FastAPI app factory, CORS, routers
    config.py            settings from environment variables
    db.py                SQLAlchemy engine, session dependency
    models.py            tables: customers, merchants, transactions, anomaly_labels
    schemas.py           Pydantic response models
    api/
      health.py          liveness and database check
      filters.py         shared filter/sort parameters and validation
      transactions.py    list, facets, export, detail and summary endpoints
    synthetic/
      catalog.py         personas, categories, cities, fictional merchants
      generator.py       normal behaviour + budget calibration
      anomalies.py       labelled anomaly injection
      io.py              CSV export and database loading
      cli.py             command-line entry point
  tests/                 pytest suite (generator, IO, API)
frontend/
  src/
    pages/               Overview and Transactions pages
    components/          filter bar, table, pagination, detail drawer, cards
    lib/                 typed API client, filter/URL state, hash router, formatting
docker-compose.yml       local PostgreSQL
.github/workflows/ci.yml backend tests, Postgres load, frontend tests and build
```

## Getting started

Requirements: Python 3.11+, Node 20+, and Docker (or any PostgreSQL 16 server).

```bash
# 1. Database
docker compose up -d db

# 2. Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env    # defaults already match docker compose
python -m app.synthetic.cli --load-db --csv ../data/synthetic
uvicorn app.main:app --reload    # http://localhost:8000/docs

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev    # http://localhost:5173
```

`DATABASE_URL` defaults to `postgresql+psycopg://finsight:finsight@localhost:5432/finsight`. Export a different value to use another server.

### Generator options

```bash
python -m app.synthetic.cli --help
python -m app.synthetic.cli --customers 1000 --start 2025-07-01 --end 2026-06-30 \
    --seed 7 --anomaly-rate 0.01 --csv ../data/synthetic --load-db
```

`--load-db` drops and recreates the FinSight tables, so running it twice does not duplicate data. With the defaults (500 customers, Jan to Jun 2026, seed 42) you get about 119,000 transactions, 1% of them labelled anomalous.

### Tests

```bash
cd backend && pytest          # 77 tests: generator realism, anomalies, IO, CLI, API, explorer
cd frontend && npm test       # 26 tests: filter/URL state, routing, formatting, API client
cd frontend && npm run build  # type check + production build
```

The backend tests use in-memory SQLite so they run without a database server. CI also loads a dataset into a real PostgreSQL service.

## API

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | Service status and a database round-trip check |
| GET | `/api/summary` | Counts, date range, debit/credit totals, spend by category |
| GET | `/api/transactions` | Filtered, sorted, paginated list with match count and debit/credit totals |
| GET | `/api/transactions/facets` | Values for the filter controls: categories, channels, countries, date and amount bounds |
| GET | `/api/transactions/export.csv` | Same filters and sort as the list, as a CSV download (up to 50,000 rows) |
| GET | `/api/transactions/{id}` | One transaction, 404 if missing |

Interactive docs are at `http://localhost:8000/docs`.

**Transaction query parameters** (shared by the list and the export):

| Parameter | Meaning |
| --- | --- |
| `q` | Case-insensitive "contains" search over merchant name, transaction ID, account ID and city (max 64 chars; `%` and `_` match literally) |
| `category` | Repeat for several: `?category=dining&category=coffee` |
| `customer_id`, `merchant_id` | Exact account or merchant |
| `direction` | `debit` or `credit` |
| `channel` | `online`, `in_store`, `pre_authorized` or `transfer` |
| `country` | Two-letter code |
| `start`, `end` | Timestamp range, start inclusive and end exclusive |
| `min_amount`, `max_amount` | Amount range, inclusive |
| `sort`, `order` | `timestamp` (default), `amount`, `merchant_name`, `category` or `customer_id`; `asc` or `desc` (default) |
| `limit`, `offset` | Page size (1 to 500, default 50) and start row (list only) |

Invalid combinations (end before start, max below min, an unknown sort field) return `422` with a message.

## Transaction explorer

The **Transactions** page (`#/transactions`) is built for working through a large table quickly:

- Search box with a 300 ms debounce, so typing "coffee" sends one request, not six. Press `/` to focus it.
- Category chips (pick several), date range, direction, channel, country, amount range and account filters. Active filters show as removable pills.
- Sortable columns, page sizes of 25 to 200, and a running match count with total spent and received for *all* matches, not just the visible page.
- Click or press Enter on a row for a detail drawer, with one-click drill-downs to everything for that account or merchant.
- **Export CSV** downloads exactly what is filtered.
- Filters live in the URL (`#/transactions?category=travel&sort=amount`), so views can be bookmarked and shared, and the back button undoes a filter change.

The drawer has a clearly marked placeholder for the anomaly score. It says "not scored yet" until the Milestone 4 model exists.

### Design decisions

- **One filter definition for two endpoints.** `api/filters.py` turns query parameters into a validated `TransactionQuery`, which both the list and the CSV export use as a FastAPI dependency. The export can't drift out of sync with what the table shows.
- **Stable paging.** Every sort adds `transaction_id` as a tiebreaker. Without it, rows with equal values (many coffees cost exactly $5.80) could appear on two pages or none, because SQL doesn't guarantee an order for ties. A test pages through a whole category and checks that no row repeats or goes missing.
- **Trigram indexes for search.** A "contains" search (`ILIKE '%text%'`) can't use a normal B-tree index, so it scanned all 119k rows (about 250 ms per request). PostgreSQL's built-in `pg_trgm` extension indexes three-letter fragments, which brings a typical search down to about 5 to 15 ms. The loader also runs `VACUUM ANALYZE` after inserting. Without it, the planner saw the indexes' unmerged "pending list" from the bulk insert, priced them as expensive and kept scanning the table.
- **Offset pagination.** Simple, and lets users jump to the last page. Its cost grows with the offset because the database still walks the skipped rows. At this size the last page loads in about 50 ms. With millions of rows, keyset ("seek") pagination would be the fix.
- **Stale responses can't win.** Each new request aborts the previous one (`AbortController`), so a slow response for an old filter never replaces a newer result. The old rows stay visible, dimmed, while the next page loads.
- **No labels in the API.** Responses use an explicit Pydantic schema (`TransactionOut`). Tests check that no list, detail or export response contains anything beyond those fields, including for transactions that are labelled anomalous.
- **No new dependencies.** Routing is a 40-line hash router and the table is plain React. Two pages don't justify a router library or a data-grid package.

## Synthetic data methodology

All data is synthetic and fictional: merchant names are invented and customers are IDs with no personal details. The generator is seeded, so the same settings always produce the same dataset.

**Customers.** Each customer gets one of five personas (student, young professional, family, retiree, high earner). The persona sets income, rent, how often they shop, their category mix and how often they travel. Each customer then gets personal noise on top: their own spend scale, category preferences, activity level and a short list of favourite merchants.

**Normal spending.**
- Daily purchase counts follow a Poisson distribution, higher on weekends for most personas.
- Amounts are log-normal per category (most purchases are small, a few are large), scaled by the customer's spend level.
- Times follow a daily rhythm per category: coffee in the morning, dining at lunch and dinner, online shopping late in the evening.
- About 93% of purchases go to the customer's favourite merchants, with a Zipf-like preference (people are habitual), and 7% go somewhere new.

**Recurring flows.** Biweekly payroll (monthly pension for retirees) as credits, rent or mortgage on the 1st at a fixed amount, utilities on a fixed day with heating bills peaking in winter, and subscriptions at a fixed price on a fixed day.

**Budget calibration.** Amounts are sampled per category, independently of income, so without a correction a student could spend three times what they earn. Each customer gets a target of 60% to 105% of their disposable income. The generator reaches it mainly by dropping purchases rather than shrinking every amount, so a coffee still costs about $6. The result is a median spend-to-income ratio close to 1, with students running slightly over budget.

**Legitimate edge cases (not labelled).** Customers take trips, domestic and abroad, and spend in person there. They also make a few large legitimate purchases. These exist on purpose, so a model can't score well by flagging "anything foreign" or "anything big".

### Injected anomalies (ground truth)

About 1% of transactions are injected anomalies, grouped into events. Each event is one realistic pattern for one customer:

| Type | Pattern |
| --- | --- |
| `amount_spike` | One purchase 15 to 45 times the customer's usual amount in that category |
| `card_testing` | 4 to 10 tiny online charges minutes apart at an unfamiliar merchant, often followed by one large purchase |
| `impossible_travel` | An in-store purchase abroad within 3 hours of an in-store purchase at home |
| `unusual_hour` | A high-value online purchase at an unfamiliar merchant between 01:00 and 05:00 |
| `account_takeover` | 2 to 5 round-number charges at money-service merchants (gift cards, crypto, transfers) in quick succession |

**Why labels live in a separate table.** The `transactions` table holds only features. Labels go in `anomaly_labels`, which the API never exposes. The detector will read `transactions` only, and evaluation code will join the labels back in. That makes label leakage, where a model accidentally sees the answer, much harder to cause by mistake.

**Why inject labelled anomalies at all?** The planned detector is unsupervised (it learns what "normal" looks like). Without ground truth there would be no honest way to report precision, recall or which anomaly types it misses. The labels make real evaluation possible in Milestone 4.

## Limitations

- The anomaly patterns are designed by hand. A model that detects them well has learned these five patterns, not real-world fraud, which is more varied and changes over time.
- All amounts are in CAD, including foreign purchases (treated as already converted). Timestamps are naive local times with no time zones.
- Customers are independent: there are no shared cards, households or fraud rings.
- Loading uses pandas `to_sql` (about 30 seconds for the default dataset). PostgreSQL `COPY` would be much faster for larger datasets.
- Tables are created with SQLAlchemy `create_all`. Schema changes after this milestone should move to Alembic migrations.
- Search is substring matching, not fuzzy or full-text search, so a typo such as "cofee" finds nothing. Searches of one or two characters can't use the trigram index and take about 100 ms.
- CSV export is capped at 50,000 rows and built in memory. The `X-Truncated` header says when the cap was hit.
- There is no authentication. Anyone who can reach the API can read every synthetic transaction.

## Roadmap

1. ✅ Project skeleton and synthetic dataset
2. ✅ Transaction explorer: search, filters, sorting, customer and merchant drill-down, CSV export
3. Analytics: Plotly charts for trends, category mix and merchant concentration
4. Anomaly detection: feature engineering, Isolation Forest (plus baselines), evaluation against labels, per-transaction explanations
5. Intelligence centre: generated reports, alerts and model monitoring
