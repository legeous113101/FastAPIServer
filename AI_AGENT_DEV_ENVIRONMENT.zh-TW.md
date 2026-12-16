# AI Agent 開發環境操作指南

本手冊適用於 `FastAPIServer` 專案。Agent 每次接手時先檢查服務與環境，不要重複啟動已運作的程序，也不要輸出或覆寫 `.env`、資料庫密碼或 PostgreSQL 資料目錄。

## 專案服務

- FastAPI / Uvicorn：`http://127.0.0.1:8000`
- Swagger UI：`http://127.0.0.1:8000/docs`
- Health（會執行 DB 連線檢查）：`http://127.0.0.1:8000/health`
- PostgreSQL：資料庫 `documents`；連線設定由根目錄 `.env` 的 `DATABASE_URL` 提供。
- 目前 Alembic head：`20261215_09`（Player Currency）
- `20261210_03` 是 Phase 2A 的歷史 Migration（新增 nullable `admin_users.hashed_password`）。
- Windows 本機資料庫叢集：`.local-postgres-data/`（已忽略，不可刪除或重建）

目前工作機沒有 Docker CLI/Engine，因此使用已安裝的 PostgreSQL 16 本機叢集，監聽 `127.0.0.1:5433`。若未來環境有 Docker，優先依下方 Compose 流程啟動。

## 接手前先檢查

從專案根目錄執行 PowerShell：

```powershell
Get-Location
Test-Path .env
Test-Path .venv\Scripts\python.exe
Get-Command docker -ErrorAction SilentlyContinue
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
  Where-Object LocalPort -in 5432,5433,8000 |
  Select-Object LocalAddress,LocalPort,OwningProcess
```

確認 `.env` 是否存在時只檢查檔案，不要 `Get-Content .env` 或將其內容貼入日誌。若 API 的 8000 與 DB 的預期連接埠已有監聽，先呼叫 health/readiness endpoint；不要再啟動第二份程序。

## 路徑 A：Docker Compose（有 Docker 時使用）

1. 確認 Docker Engine 已啟動：`docker --version`、`docker compose version`。
2. 若 `.env` 不存在，才從範例建立：

   ```powershell
   Copy-Item .env.example .env
   ```

   若 `.env` 已存在，不要覆蓋；只確認 `POSTGRES_DB`、`POSTGRES_USER`、`POSTGRES_PASSWORD`、`JWT_SECRET_KEY` 有設定，並確保 DB 值和連線字串相符。JWT 密鑰至少 32 字元且須隨機產生；不可輸出密鑰。
3. 從專案根目錄啟動：

   ```powershell
   docker compose up -d --build
   docker compose ps
   docker compose logs --tail 100 db api
   ```

   Compose 會保留 API 主機連接埠 `8000`、PostgreSQL `5432` 與 `postgres_data` Volume。API 容器啟動時先執行 `alembic upgrade head`，成功後才啟動 Uvicorn。
4. 確認 `/health`、`/docs` 回 `200`，並以 `docker compose exec api alembic current` 確認 Migration 版本。

停止並保留資料：`docker compose down`。不要使用 `docker compose down -v`，除非使用者明確要求清除資料庫 Volume。

## 路徑 B：這台 Windows 工作機的本機 PostgreSQL

### 1. 確認或啟動 PostgreSQL

先檢查叢集，不要執行 `initdb`：

```powershell
$pgData = Join-Path (Get-Location) '.local-postgres-data'
$pgBin = 'C:\Program Files\PostgreSQL\16\bin'
& "$pgBin\pg_ctl.exe" -D $pgData status
```

若回報沒有 server，再啟動既有叢集（使用 5433，避免與其他 PostgreSQL 服務衝突）：

```powershell
& "$pgBin\pg_ctl.exe" -D $pgData `
  -l (Join-Path (Get-Location) '.local-postgres.log') `
  -o '-h 127.0.0.1 -p 5433' -w start
& "$pgBin\pg_isready.exe" -h 127.0.0.1 -p 5433
```

`pg_isready` 應回報 accepting connections。連線帳密只從本機 `.env` 讀取或安全地向使用者確認，不要寫入手冊、Git、回覆或終端輸出。

### 合成遊戲資料（僅開發/測試環境）

合成資料 CLI 預設禁止執行。只有確認連線目標為開發或測試資料庫後，才可在本機 `.env` 設定 `APP_ENV=development`（或 `test`）及 `SYNTHETIC_DATA_ENABLED=true`。Production 或其他環境會在連線資料庫前被拒絕。CLI 範例及 append-only 歷史清理限制請見 README 的 Phase 3E 說明。

### 2. 套用 Migration 並啟動 API

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.cli create-admin
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Uvicorn 命令應在前景終端保持執行。`DATABASE_URL` 從 `.env` 載入；目前本機 PostgreSQL 使用 5433。不要改用 `create_all()`、drop/recreate 或 `initdb` 來處理既有資料。

## 啟動後驗證

另開一個 PowerShell 視窗：

```powershell
Invoke-WebRequest http://127.0.0.1:8000/health
Invoke-WebRequest http://127.0.0.1:8000/docs
Invoke-WebRequest http://127.0.0.1:8000/openapi.json
& 'C:\Program Files\PostgreSQL\16\bin\pg_isready.exe' -h 127.0.0.1 -p 5433
.\.venv\Scripts\alembic.exe current
```

Health、Swagger UI、OpenAPI 預期 HTTP `200`；Alembic 預期顯示 `20261213_05 (head)`。`/health` 成功代表 API 也完成一次資料庫查詢。除 `/health` 和 `/api/v1/auth/login` 外，其餘 API 需要 Bearer Token。在 `/docs` 先呼叫 login，複製 access token，按 Authorize 輸入 token，再測試受保護 API。

建立管理員使用隱藏密碼輸入的 CLI，不要透過公開註冊端點：

```powershell
.\.venv\Scripts\python.exe -m app.cli create-admin
```

Migration 前已存在的管理員會保留，但密碼是空值且無法登入。使用以下指令逐一設定密碼：

```powershell
.\.venv\Scripts\python.exe -m app.cli set-admin-password <username>
```

測試使用獨立的 SQLite 資料庫，不會使用 `.env` 的開發 PostgreSQL：

```powershell
.\.venv\Scripts\pytest.exe -q
```

## 停止服務

- API：在執行 Uvicorn 的終端按 `Ctrl+C`。
- 本機 PostgreSQL：只在使用者要求停止 DB 時，使用 `pg_ctl -D .local-postgres-data stop -m fast`。不要刪除 `.local-postgres-data/`。
- Compose：使用 `docker compose down`，保留 `postgres_data`。

## 常見問題

- **8000 已被占用**：先用 `Get-NetTCPConnection` 找出程序；若 API 已在跑，直接使用，不要另開一份。
- **5433 沒有回應**：先 `pg_ctl ... status`，再按上方步驟啟動既有叢集；不可重新 `initdb`。
- **Health 非 200**：檢查 Uvicorn 終端錯誤、`pg_isready` 和 `alembic current`。不要輸出 `.env` 內容。
- **Migration 尚未最新**：先確認連線目標是正確的開發資料庫，再執行 `alembic upgrade head`；不要對資料庫執行 downgrade，除非使用者明確要求。
- **API 回 401**：使用 login API 換取仍有效的 token，並在 Swagger 的 Authorize 貼上 token。設定密碼請用 CLI，勿嘗試明文更新資料庫。
- **端口或 DB 設定變更**：先確認不會覆蓋使用中的環境，再同步更新 `.env` 與 Compose 設定。

## 本次啟動狀態（2026-12-10）

- Docker 不可用；使用本機 PostgreSQL 16，`127.0.0.1:5433` accepting connections。
- FastAPI/Uvicorn 開發模式正在 `127.0.0.1:8000` 執行。
- `/health`、`/docs`、`/openapi.json` 均回 HTTP `200`。
- 專案現在要求 `JWT_SECRET_KEY`；不要從環境輸出密鑰。
- Phase 2A 測試使用獨立 SQLite，JWT / Argon2 測試涵蓋 login、過期與簽章驗證及保護 API。
