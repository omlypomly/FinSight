# FinSight

FinSight is a full-stack fintech analytics platform. It generates a realistic synthetic card-transaction dataset, stores it in PostgreSQL, serves it through a FastAPI backend, and shows it in a React dashboard. Later milestones add a trained anomaly detection model with explanations for each flag.

![Overview dashboard](docs/images/overview.png)

> **Status: Milestone 1 of 5.** The project skeleton and the synthetic data pipeline work end to end. **No machine-learning model exists yet.** The dataset includes labelled anomalies so a model can be evaluated properly once it is built.

## Features

| Feature | Status |
| --- | --- |
| Synthetic transaction generator (personas, recurring bills, travel, labelled anomalies) | ✅ Done |
| PostgreSQL schema and loader, CSV export | ✅ Done |
| FastAPI: health, dataset summary, filtered/paginated transactions | ✅ Done |
| React overview dashboard (live data from the API) | ✅ Done |
| Transaction explorer with search and filters | ⏳ Milestone 2 |
| Interactive analytics (Plotly) | ⏳ Milestone 3 |
| ML anomaly detection, evaluation and explanations | ⏳ Milestone 4 |
| Intelligence / reporting centre | ⏳ Milestone 5 |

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
    api/                 health and transaction endpoints
    synthetic/
      catalog.py         personas, categories, cities, fictional merchants
      generator.py       normal behaviour + budget calibration
      anomalies.py       labelled anomaly injection
      io.py              CSV export and database loading
      cli.py             command-line entry point
  tests/                 pytest suite (generator, IO, API)
frontend/
  src/                   React app, typed API client, components, styles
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
cd backend && pytest          # 41 tests: generator realism, anomalies, IO, CLI, API
cd frontend && npm test       # formatting and API client
cd frontend && npm run build  # type check + production build
```

The backend tests use in-memory SQLite so they run without a database server. CI also loads a dataset into a real PostgreSQL service.

## API

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | Service status and a database round-trip check |
| GET | `/api/summary` | Counts, date range, debit/credit totals, spend by category |
| GET | `/api/transactions` | Paginated list. Filters: `customer_id`, `category`, `direction`, `start`, `end`, `min_amount`, `max_amount`, `limit` (1 to 500), `offset` |
| GET | `/api/transactions/{id}` | One transaction, 404 if missing |

Interactive docs are at `http://localhost:8000/docs`.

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

## Roadmap

1. ✅ Project skeleton and synthetic dataset
2. Transaction explorer: search, filters, sorting, customer drill-down
3. Analytics: Plotly charts for trends, category mix and merchant concentration
4. Anomaly detection: feature engineering, Isolation Forest (plus baselines), evaluation against labels, per-transaction explanations
5. Intelligence centre: generated reports, alerts and model monitoring
