# Phase 1：啟動、Migration 與驗收手冊

本文件說明如何在新環境啟動 Game Management API，套用 Alembic Migration，並驗證 FastAPI 與 PostgreSQL 之間的資料流程。程式碼與本機環境設定分開；`.env`、虛擬環境及 PostgreSQL 資料目錄不得提交。

## 1. 新環境需求

- Git
- Docker Desktop（Windows/macOS）或 Docker Engine 與 Compose v2（Linux）
- Git Bash/PowerShell/終端機皆可；下方命令以 PowerShell 為例

Compose 方式不需要在主機安裝 Python 或 PostgreSQL。確認容器引擎已啟動：

```powershell
docker --version
docker compose version
```

## 2. Clone 並啟動服務

```powershell
git clone https://github.com/legeous113101/FastAPIServer.git
Set-Location FastAPIServer
Copy-Item .env.example .env
```

`.env.example` 的帳密只適用於本機開發。正式或共享環境請先修改 `POSTGRES_PASSWORD`，並讓 API 的 `DATABASE_URL`/Compose 變數一致；不要把真實 `.env` 加入 Git。

啟動 API 與 DB：

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail 100 db api
```

API 容器啟動命令先執行 `alembic upgrade head`，成功後才啟動 Uvicorn。DB 的 `pg_isready` health check 通過後，Compose 才會啟動 API。連接埠與儲存設定維持現有值：API `8000`、PostgreSQL `5432`、named volume `postgres_data`。

就緒位置：

- 健康/DB 連線：<http://localhost:8000/health>，預期 200 `{"status":"ok"}`
- Swagger：<http://localhost:8000/docs>
- OpenAPI JSON：<http://localhost:8000/openapi.json>

## 3. 檢查 Migration 和資料表

```powershell
docker compose exec api alembic current
docker compose exec -T db psql -U documents -d documents -c "SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name;"
```

目前 Migration head 為 `20261209_02`，應存在 `documents`、`admin_users`、`players`、`alembic_version`。新環境升級方式：

```powershell
docker compose exec api alembic upgrade head
```

在本機 Python 環境可執行 `alembic current`、`alembic upgrade head`。回退新遊戲資料表（此操作會刪除 AdminUser/Player 表內資料）：

```powershell
alembic downgrade 20261209_01
```

舊文件基線表會保留，避免 Migration 回退時刪除既有文件資料。重新套用：`alembic upgrade head`。

## 4. API 端點

所有路徑以 `/api/v1` 為前綴。

| Method | Path | 成功狀態 | 說明 |
| --- | --- | ---: | --- |
| POST | `/admin-users` | 201 | 建立後台管理員 |
| GET | `/admin-users` | 200 | 分頁列出管理員 |
| GET | `/admin-users/{id}` | 200 | 查詢單一管理員 |
| PUT | `/admin-users/{id}` | 200 | 更新提供的欄位 |
| DELETE | `/admin-users/{id}` | 204 | 刪除管理員 |
| POST | `/players` | 201 | 建立玩家 |
| GET | `/players` | 200 | 分頁、搜尋、篩選、排序玩家 |
| GET | `/players/{id}` | 200 | 查詢單一玩家 |
| PUT | `/players/{id}` | 200 | 更新提供的欄位 |
| DELETE | `/players/{id}` | 204 | 刪除玩家 |
| POST | `/documents` | 201 | 既有文件 CRUD |
| GET/PATCH/DELETE | `/documents/{id}` | 200/200/204 | 既有文件 CRUD |

玩家列表參數：`page`（預設 1）、`page_size`（預設 20，上限 100）、`keyword`（搜尋 player_code/nickname/email）、`status`（active/suspended/banned）、`level`（>=1）、`sort_by`（created_at/level）、`sort_order`（asc/desc）。管理員列表也有 page/page_size。

錯誤狀態：空更新本文回 400；資源不存在回 404；username/email/player_code 唯一欄位重複回 409；資料驗證失敗回 422；未預期資料庫錯誤回 500 且不洩漏資料庫細節。所有錯誤均使用 `{"detail":"..."}` 格式。

## 5. pytest 隔離測試

在本機安裝開發相依套件後執行：

```powershell
python -m pip install -e . pytest httpx ruff
pytest -q
ruff check .
ruff format --check .
```

`tests/conftest.py` 將 API 的資料庫 Dependency Override 指向獨立 SQLite 記憶體資料庫；每個 test fixture 建立及清理自己的 schema。Migration 測試則在 pytest 臨時目錄建立獨立 SQLite 檔案並清理。兩者都不使用 `.env` 的 PostgreSQL 開發資料。AdminUser 和 Player 測試會檢查回應本文及實際資料，不只檢查狀態碼。

## 6. 本機 Python + Compose DB

若要在主機上熱重載 API、但使用 Compose PostgreSQL：

```powershell
Copy-Item .env.example .env
docker compose up -d db
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

主機 Python 的 `DATABASE_URL` 使用 `localhost:5432`；只有 API 在容器中時，容器內連線主機才使用服務名稱 `db`。

## 7. 資料安全與停止服務

- `.env`、`.venv`、SQLite 測試快取、`.local-postgres-data/` 已列入 `.gitignore`/`.dockerignore`。
- Compose 範例帳密只供本機；正式環境應使用安全密鑰注入方式。密碼中若有 URL 保留字，請在 `DATABASE_URL` 中 percent-encode。
- 停止 Compose 並保留資料：`docker compose down`。
- `docker compose down -v` 會刪除 `postgres_data` 的全部資料，僅在明確要清空 DB 時使用。
- Schema 演進應新增 Alembic Revision；不要在 API startup 執行 `create_all()` 或 drop/recreate。

## 8. 本次 Phase 1 驗收紀錄

- PostgreSQL 16.16 上 `alembic upgrade head` 成功，Migration current 為 `20261209_02`；`downgrade 20261209_01` 與再升級亦成功。舊 `documents` 表保留。
- pytest：30 passed；API 的 SQLite in-memory fixture 及 Migration 的臨時 SQLite DB 均與開發資料庫隔離。
- Ruff：`ruff check .` 通過，格式檢查通過。
- 實際 PostgreSQL-backed API 驗證：Health/OpenAPI、AdminUser 與 Player 建立/讀取/更新/刪除、重複唯一值 409、分頁搜尋篩選、資料庫直接讀回、404/422 均通過。
- 本執行環境沒有 Docker，所以未能執行 `docker compose up` 或容器內 Swagger 操作；新環境依第 2 節啟動後，可按 Swagger UI 驗證。

\n
