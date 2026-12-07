# Document API

Python 3.11+ / FastAPI / SQLAlchemy 2 / PostgreSQL document CRUD starter.

## Start with Docker Compose

```sh
docker compose up --build
```

API docs: <http://localhost:8000/docs> · Health: <http://localhost:8000/health>

## Local Python environment

Install [uv](https://docs.astral.sh/uv/), then:

```sh
uv sync
docker compose up -d db
uv run uvicorn app.main:app --reload
```

Set `DATABASE_URL` to override the default connection. For local PostgreSQL started by Compose, the default is `postgresql+psycopg://documents:documents@localhost:5432/documents`.

## API

All CRUD routes use `/api/v1/documents`:

- `POST /api/v1/documents` — create; returns **201**.
- `GET /api/v1/documents` — list; returns **200**.
- `GET /api/v1/documents/{id}` — fetch one; returns **200** or **404**.
- `PATCH /api/v1/documents/{id}` — update provided fields; returns **200** or **404**.
- `DELETE /api/v1/documents/{id}` — delete; returns **204** or **404**.

Create body: `{"title":"Example","content":"Document body"}`. Titles are required and limited to 200 characters; content must be non-empty. Invalid input or UUIDs return **422** using FastAPI's validation responses. Interactive OpenAPI docs are at `/docs`.

Tables are created on startup for this starter. For production schema changes, add Alembic migrations.
