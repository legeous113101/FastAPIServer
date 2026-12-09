# 專案掃描與程式碼說明

## 專案意圖

這是一個使用 FastAPI 建置的文件（Document）CRUD REST API starter。專案以 PostgreSQL 儲存資料，透過 SQLAlchemy 2 進行資料庫操作，並使用 Pydantic 定義建立、更新與回傳資料的格式。

主要用途包括：

- 示範 FastAPI 的路由、Dependency Injection、生命週期與 OpenAPI 文件。
- 示範 SQLAlchemy ORM、資料庫連線與資料表建立流程。
- 提供基本的新增、查詢、更新與刪除文件功能。
- 示範可由 Docker Compose 同時啟動 API 與 PostgreSQL。

專案目前定位為入門或模板型專案，不包含使用者認證、權限控制、背景工作、遷移工具或完整測試套件。

## 技術堆疊

| 類別 | 技術 |
| --- | --- |
| 語言 | Python 3.10+ |
| Web 框架 | FastAPI |
| ASGI Server | Uvicorn |
| ORM | SQLAlchemy 2 |
| 資料驗證 | Pydantic / Pydantic Settings |
| 資料庫 | PostgreSQL 16 |
| PostgreSQL 驅動 | psycopg 3 |
| 容器化 | Docker / Docker Compose |
| 專案與套件管理 | uv、Hatchling |
| 稽核工具 | Ruff |

Docker 映像採用 Python 3.12 slim；專案設定則將最低支援版本宣告為 Python 3.10。

## 程式碼結構

```text
FastAPIServer/
├── app/
│   ├── __init__.py
│   ├── main.py        # FastAPI 應用建立、生命週期與健康檢查
│   ├── routes.py      # /documents 的 CRUD 路由
│   ├── models.py      # SQLAlchemy Document 資料模型
│   ├── schemas.py     # Pydantic 輸入與輸出模型
│   ├── database.py    # SQLAlchemy engine、session 與相依注入
│   └── config.py      # 環境設定與 DATABASE_URL
├── pyproject.toml     # 專案中繼資料、相依套件與工具設定
├── Dockerfile         # API 容器建置方式
├── compose.yaml       # API 與 PostgreSQL 服務編排
├── .env.example       # 本機資料庫連線範例
├── .gitignore         # Python、環境與快取檔案忽略規則
└── README.md          # 基本啟動與 API 使用說明
```

目前專案沒有測試目錄，也沒有 Alembic 遷移目錄。

## 啟動流程

### 應用啟動

`app.main:app` 是 FastAPI 入口：

1. 匯入 `app.models`，確保 SQLAlchemy 已註冊 `Document` 模型。
2. 建立 FastAPI 應用並掛載版本前綴為 `/api/v1` 的路由器。
3. 應用啟動時呼叫 `Base.metadata.create_all(bind=engine)`，依 ORM 模型建立尚未存在的資料表。
4. 提供 `GET /health` 健康檢查端點。
5. FastAPI 自動提供互動式 `/docs` 與 `/redoc` 文件。

目前啟動時直接建立資料表；正式環境若資料結構頻繁變更，應改用 Alembic 管理資料庫遷移。

### 使用 Docker Compose 啟動

```sh
docker compose up --build
```

`compose.yaml` 會啟動：

- `db`：PostgreSQL 16，使用 volume `postgres_data` 保存資料。
- `api`：透過專案 Dockerfile 建置並監聽連接埠 `8000`。
- API 會在資料庫健康檢查通過後啟動。
- 預設資料庫連線資訊為 `documents/documents/documents`，對應資料庫名稱、使用者與密碼皆為 `documents`。

### 使用本機 Python 啟動

```sh
uv sync
docker compose up -d db
uv run uvicorn app.main:app --reload
```

本機模式需讓 PostgreSQL 在 `localhost:5432` 可連線。也可複製 `.env.example` 為 `.env` 並調整 `DATABASE_URL`。

## 核心模組說明

### `app/config.py`

使用 `pydantic-settings` 的 `BaseSettings`：

- 預設讀取 `.env`。
- 預設資料庫連線指向本機 PostgreSQL。
- 可透過環境變數 `DATABASE_URL` 覆寫預設值。
- 未知設定欄位會被忽略。

### `app/database.py`

- 使用設定中的 `DATABASE_URL` 建立 SQLAlchemy `engine`。
- 啟用 `pool_pre_ping=True`，確保連線池能在使用前檢查連線是否有效。
- `SessionLocal` 是 SQLAlchemy session 工廠。
- `get_db()` 使用依賴注入建立並管理每次請求的資料庫 Session。
- Session 結束時會自動關閉；操作成功與失敗由路由中的 `commit()` 行為控制。

### `app/models.py`

定義單一 `Document` 資料表：

| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| `id` | UUID | 主鍵；建立物件時預設產生 UUID |
| `title` | VARCHAR(200) | 必填、建立索引 |
| `content` | TEXT | 必填文件內容 |
| `created_at` | TIMESTAMP with timezone | 資料庫建立時預設為目前時間 |
| `updated_at` | TIMESTAMP with timezone | 建立時設為目前時間，更新時由資料庫更新 |

資料表名稱為 `documents`。

### `app/schemas.py`

Pydantic 負責 HTTP 輸入與輸出驗證：

- `DocumentCreate`
  - `title`：至少 1 個字元，最多 200 個字元。
  - `content`：至少 1 個字元。
- `DocumentUpdate`
  - `title` 與 `content` 均為選填。
  - 未提供的欄位不會覆寫現有值。
  - 若欄位被提供，仍必須符合相同的長度限制。
- `DocumentResponse`
  - 回傳 UUID、標題、內容及建立／更新時間。
  - 啟用 `from_attributes=True`，可直接從 SQLAlchemy ORM 模型序列化。

未驗證輸入會由 FastAPI 回傳 422。

### `app/routes.py`

路由器的基礎前綴為 `/documents`，由 `app.main.py` 再加上 `/api/v1`，因此完整路徑為 `/api/v1/documents`。

| 方法 | 路徑 | 功能 | 成功狀態 |
| --- | --- | --- | --- |
| POST | `/api/v1/documents` | 建立文件 | 201 |
| GET | `/api/v1/documents` | 列出全部文件 | 200 |
| GET | `/api/v1/documents/{id}` | 查詢單一文件 | 200 |
| PATCH | `/api/v1/documents/{id}` | 部分更新文件 | 200 |
| DELETE | `/api/v1/documents/{id}` | 刪除文件 | 204 |

查詢結果依 `created_at` 降序排列，也就是最新建立的文件會排在前面。單一查詢與刪除／更新若找不到對應 UUID，會回傳 404。

路徑中的 `{document_id}` 使用 Python `UUID` 型別，因此無效 UUID 會被 FastAPI 驗證為 422。

## 一次 CRUD 請求如何流動

以建立文件為例：

1. 用戶端送出 `POST /api/v1/documents` 與 JSON 本文。
2. FastAPI 使用 `DocumentCreate` 驗證與轉換本體。
3. `Depends(get_db)` 建立 SQLAlchemy Session。
4. 路由建立 `Document(**payload.model_dump())` ORM 模型物件。
5. 呼叫 `db.add()`、`db.commit()` 與 `db.refresh()` 寫入並重新載入資料。
6. FastAPI 使用 `DocumentResponse` 序列化結果並回傳 201。

更新時，路由使用 `payload.model_dump(exclude_unset=True)` 只取得實際提供的欄位，避免將未提供的欄位覆寫為 `null` 或預設值。

## 設定與部署

`Dockerfile`：

- 使用 `python:3.12-slim`。
- 設定不產生 `.pyc`、不緩衝 stdout。
- 以工作目錄 `/app` 安裝專案。
- 執行 Uvicorn，監聽所有介面上的 `8000` port。

`.env.example`：

- 提供本機開發用資料庫連線字串。
- Docker Compose 的 API 不使用此檔案，而是由 `compose.yaml` 直接設定容器網路中的資料庫位址 `db`。

`.gitignore`：

- 排除虛擬環境、`.env`、Python 快取、建置產物、測試與編輯器快取。
- 保留 `.env.example`，讓環境設定範例可提交到版本控制。

## API 使用範例

建立文件：

```json
POST /api/v1/documents
{
  "title": "Example",
  "content": "Document body"
}
```

部分更新：

```json
PATCH /api/v1/documents/<UUID>
{
  "title": "Updated title"
}
```

啟動後可於以下位置操作：

- Swagger UI：`http://localhost:8000/docs`
- ReDoc：`http://localhost:8000/redoc`
- 健康檢查：`http://localhost:8000/health`

## 現況與可擴充方向

專案目前有清楚的分層，但仍可視需求補強：

- 新增自動化測試：路由、驗證、資料庫交易與健康檢查。
- 新增 Alembic migration，不再依賴啟動時 `create_all()`。
- 補充例外處理與資料庫交易 rollback。
- 新增分頁、搜尋、排序與篩選功能。
- 新增使用者、權限及認證機制。
- 設定不同環境的設定檔與密鑰管理。
- 新增日誌、監控、指標及容器健康檢查。
- 在生產環境加入更嚴格的容器、資料庫備份與遷移流程。
