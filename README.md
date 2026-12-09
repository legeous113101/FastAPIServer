# Game Management API

FastAPI + PostgreSQL 的遊戲後台管理 API。保留既有文件 CRUD，並提供 AdminUser 與 Player 管理、Alembic Migration 和隔離的 pytest。

## 技術與需求

- Python 3.10+
- FastAPI、Pydantic 2、SQLAlchemy 2、Psycopg 3
- PostgreSQL 16
- Alembic 管理資料庫版本
- pytest + SQLite 隔離資料庫執行測試

## Docker Compose 啟動

```powershell
Copy-Item .env.example .env
# 開發用範例密碼只供本機使用；部署前請替換為安全密碼
docker compose up -d --build
docker compose ps
docker compose logs --tail 100 api db
```

API 容器會先執行 `alembic upgrade head`，成功後再啟動 Uvicorn。Compose 保留 PostgreSQL 主機連接埠 `5432`、API `8000` 和 `postgres_data` Volume。

- Swagger UI：<http://localhost:8000/docs>
- Health（同時檢查 DB 連線）：<http://localhost:8000/health>

## 本機 Python 開發

先準備 PostgreSQL，複製 `.env.example` 為 `.env`，確認 `DATABASE_URL` 指向本機資料庫，再執行：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

也可安裝 uv 後執行 `uv sync`、`uv run alembic upgrade head`、`uv run uvicorn app.main:app --reload`。

## API

所有 API 使用 `/api/v1` 前綴。建立/更新資料請查看 `/docs` 的 Pydantic Schema。

| 資源 | Methods / Paths |
| --- | --- |
| 文件（既有） | `POST/GET /documents`、`GET/PATCH/DELETE /documents/{id}` |
| 管理員 | `POST/GET /admin-users`、`GET/PUT/DELETE /admin-users/{id}` |
| 玩家 | `POST/GET /players`、`GET/PUT/DELETE /players/{id}` |

管理員與玩家列表皆回傳 `items/page/page_size/total/pages`。玩家列表可用 `page`、`page_size`（最大 100）、`keyword`、`status`、`level`、`sort_by=created_at|level`、`sort_order=asc|desc`。

狀態碼：新增 201、查詢/更新 200、刪除 204、無效更新/資源不存在/重複唯一欄位分別為 400/404/409、Schema 驗證失敗 422；資料庫錯誤回傳不含內部細節的 500。

## Migration

```powershell
alembic current
alembic upgrade head
alembic downgrade 20261209_01  # 移除 AdminUser/Player，保留舊文件表
alembic upgrade head
```

第一個基線 Migration 會在乾淨資料庫建立舊 `documents` 表；若原表已存在則保留其資料。第二個 Migration 建立 `admin_users` 和 `players`。啟動時不會自動 drop/recreate 表。

## 測試與品質檢查

```powershell
pytest -q
ruff check .
ruff format --check .
```

API 測試透過 FastAPI dependency override 使用 SQLite 記憶體資料庫，每個測試獨立建表並在結束後清理；Migration 測試使用 pytest 臨時目錄中的獨立 SQLite 檔案。兩者都不會碰開發 PostgreSQL。

本階段不含登入、密碼、RBAC、Alembic 自動生成流程或生產密鑰；Compose 預設值只供本機開發，請透過 `.env` 設置正式環境密碼。
