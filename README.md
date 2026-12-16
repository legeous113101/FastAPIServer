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
# 先將 .env 的 JWT_SECRET_KEY 設為隨機密鑰（至少 32 字元）
python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up -d --build
docker compose ps
docker compose logs --tail 100 api db
```

API 容器會先執行 `alembic upgrade head`，成功後再啟動 Uvicorn。Compose 保留 PostgreSQL 主機連接埠 `5432`、API `8000` 和 `postgres_data` Volume。

- Swagger UI：<http://localhost:8000/docs>
- Health（同時檢查 DB 連線）：<http://localhost:8000/health>

## 本機 Python 開發

先準備 PostgreSQL，複製 `.env.example` 為 `.env`，設定隨機 `JWT_SECRET_KEY`，確認 `DATABASE_URL` 指向本機資料庫，再執行：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.cli create-admin
.\.venv\Scripts\python.exe -m app.cli seed-rbac
$username = Read-Host "剛建立的管理員 username"
.\.venv\Scripts\python.exe -m app.cli bootstrap-super-admin "$username"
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
| 角色 | `GET/POST /roles`、`GET/PUT/DELETE /roles/{id}`、`GET/PUT /roles/{id}/permissions` |
| 權限目錄 | `GET /permissions` |
| 管理員角色 | `GET /admin-users/{id}/roles`、`POST/DELETE /admin-users/{id}/roles/{role_id}` |
| 驗證 | `POST /auth/login` |

管理員與玩家列表皆回傳 `items/page/page_size/total/pages`。玩家列表可用 `page`、`page_size`（最大 100）、`keyword`、`status`、`level`、`sort_by=created_at|level`、`sort_order=asc|desc`。

狀態碼：新增 201、查詢/更新 200、刪除 204、無效更新/資源不存在/重複唯一欄位分別為 400/404/409、Schema 驗證失敗 422；資料庫錯誤回傳不含內部細節的 500。

除 `/api/v1/auth/login` 和 `/health` 外，API 都需要 `Authorization: Bearer <access_token>`。登入採 JSON `{ "username": "...", "password": "..." }`，Access Token 預設 30 分鐘。管理員密碼最少 12 字元，由 Argon2 雜湊後儲存；AdminUser API 可建立管理員或更新密碼，但不會回傳雜湊欄位。沒有公開註冊 API。

通過登入後仍需符合端點所需 Permission，否則回 403。Super Admin、Operator、Viewer 為不可透過 API 變更的系統角色；Super Admin 初始化只透過 CLI，管理員不能修改自己的角色或自己所屬自訂角色的權限。詳見下方 RBAC 初始化指令。

### 建立或重設管理員密碼

完整步驟請見[建立第一個管理員帳號](docs/CREATE_FIRST_ADMIN.zh-TW.md)。

初次部署（或新增管理員）：

```powershell
.\.venv\Scripts\python.exe -m app.cli create-admin
```

Migration 前已存在的管理員會保留，但密碼欄位為空且無法登入。逐一設定其密碼：

```powershell
.\.venv\Scripts\python.exe -m app.cli set-admin-password YOUR_USERNAME
```

CLI 會隱藏輸入密碼並要求確認，不會輸出密碼。Compose 使用同一組 CLI 時請先執行 `docker compose exec api python -m app.cli create-admin`（已啟動容器且 migration 完成後）。

Swagger：開啟 `/docs`，先用 `POST /api/v1/auth/login` 取得 `access_token`，按 **Authorize** 輸入 token（不需自行加 `Bearer ` 前綴），再呼叫受保護 API。

## Migration

```powershell
alembic current
alembic upgrade head
alembic downgrade 20261209_01  # 移除 AdminUser/Player，保留舊文件表
alembic upgrade head
```

Phase 2A 新增 `20261210_03`，只在既有 `admin_users` 上新增 nullable `hashed_password`。升級保留所有現有管理員；降級會移除該欄位（包含已設定的雜湊），但不刪管理員資料。不要在正式資料庫上為了測試執行 downgrade。

Phase 2B 新增 `20261213_04`，建立 Role、Permission 與兩張多對多關聯表。套用 migration 後，建立第一個管理員並初始化權限：

```powershell
.\.venv\Scripts\python.exe -m app.cli create-admin
.\.venv\Scripts\python.exe -m app.cli seed-rbac
$username = Read-Host "剛建立的管理員 username"
.\.venv\Scripts\python.exe -m app.cli bootstrap-super-admin "$username"
```

`seed-rbac` 可重複執行，會建立/修復權限目錄及三個系統角色的預設權限；`bootstrap-super-admin` 只接受一個既有管理員，重複指定同一帳號安全成功，指定其他帳號則拒絕。HTTP API 不允許指派或移除 Super Admin。系統角色不能透過 API 修改或刪除；請用自訂角色調整權限。

RBAC API：`/api/v1/roles` 管理自訂角色，`/api/v1/permissions` 查詢權限目錄，`/api/v1/admin-users/{id}/roles` 查詢角色，並以 `POST/DELETE /api/v1/admin-users/{id}/roles/{role_id}` 指派/移除非系統角色。角色權限使用 `GET/PUT /api/v1/roles/{id}/permissions` 查詢及整組更新。管理員不能修改自己的角色指派，也不能修改已指派給自己的自訂角色權限。

第一個基線 Migration 會在乾淨資料庫建立舊 `documents` 表；若原表已存在則保留其資料。第二個 Migration 建立 `admin_users` 和 `players`。啟動時不會自動 drop/recreate 表。

## 測試與品質檢查

```powershell
pytest -q
ruff check .
ruff format --check .
```

API 測試透過 FastAPI dependency override 使用 SQLite 記憶體資料庫，每個測試獨立建表並在結束後清理；Migration 測試使用 pytest 臨時目錄中的獨立 SQLite 檔案。兩者都不會碰開發 PostgreSQL。

## VS Code 中斷點除錯

專案提供 `.vscode/settings.json` 和 `.vscode/launch.json`。請安裝/啟用 Microsoft Python 與 Python Debugger 擴充功能，並確認 VS Code 選用 `.venv\Scripts\python.exe`。

1. 確認 PostgreSQL 已啟動、`.env` 指向正確 DB；執行 `alembic upgrade head` 套用尚未執行的 Migration。
2. 在程式碼行號左側點一下設定中斷點。
3. 開啟 **Run and Debug**，選擇 **FastAPI: Debug API** 後按 **F5**。API 會在 `127.0.0.1:8000` 由 debugger 啟動；若已有 API 佔用 8000，請先停止該程序。此設定不啟用自動重載，以確保中斷點附加於正在除錯的程序。
4. 測試可選 **Pytest: Debug Current File** 或 **Pytest: Debug All**。測試設定固定使用 `DATABASE_URL=sqlite://`，不會連到 `.env` 的開發 PostgreSQL。

JWT 是短效、無 refresh token 的 Bearer Access Token；目前沒有登入速率限制或 Token 撤銷清單。Permission 每次請求都由資料庫即時查詢，變更角色指派或自訂角色權限會立即生效。變更 JWT secret 會使既有 Token 全部失效。正式環境需妥善保管隨機 JWT secret、限制 API 網路存取並使用 HTTPS。

## Phase 2C：Audit Log

- Migration `20261213_05` 建立 `audit_logs`，在 PostgreSQL 使用 JSONB 保存快照，並建立查詢索引及阻擋 UPDATE/DELETE 的資料庫 Trigger。執行 `alembic upgrade head` 套用；不要在使用中的資料庫降級。
- Migration 後重新執行 `python -m app.cli seed-rbac`，加入 `audit_log:read`。Seed 可重複執行，會更新內建 Super Admin 的 Permission 集合，不會把角色指派給任何帳號。
- 唯讀 API：`GET /api/v1/audit-logs` 和 `GET /api/v1/audit-logs/{log_id}`，都需要 `audit_log:read`。列表可用 `page`、`page_size`（最大 100）、`actor_id`、`action`、`resource_type`、`resource_id`、`status`、`created_after`、`created_before` 篩選。
- AdminUser、Player、Role、角色 Permission、管理員角色指派及 Document 的成功異動，會與稽核紀錄在同一個交易提交。登入失敗、401 和 403 使用獨立交易，避免被請求交易的 rollback 一併取消。
- 快照使用各資源欄位白名單並過濾認證資訊。actor ID 不設外鍵，刪除管理員後仍保留稽核歷史；沒有稽核紀錄的更新或刪除 API。
## Phase 3A：Player Management

- Migration `20261213_06` 在既有 `players` 表新增 nullable 的 `banned_at`、`ban_reason`、`banned_by`，並加上管理列表索引。既有玩家資料保留；歷史上已是 banned 的玩家不會被填入虛構原因。
- 套用 Migration 後執行 `python -m app.cli seed-rbac`，以冪等方式新增 `player:ban` 和 `player:unban` 權限。
- `GET /api/v1/players` 支援 `player_id`、keyword、status、level、註冊時間區間、分頁，以及 `created_at`、`updated_at`、`level` 排序。回應保留 `pages` 並新增相同值的 `total_pages`。
- `POST /api/v1/players/{id}/ban` 和 `/unban` 要求原因，分別需要 `player:ban`、`player:unban`。玩家 `PUT` Route 目前停用；玩家基本資料更新需求待確認後再開放。
- API 請求在認證及授權查詢前開啟單一 Transaction；所有業務 Service 和成功 AuditLog 共用該交易。Service 只 flush，不 commit；請求成功時由 `get_db` 統一提交，例外則 rollback。安全事件仍以獨立交易保存。

## Game Catalog：Item 與 Currency Definitions

- Migration `20261214_07` 新增 `item_definitions` 與 `currency_definitions`，各自有 UUID、唯一且穩定的 `code`、`name`、`description`、`is_active` 及建立/更新時間。Migration `20261215_08` 為 Item 加入 `is_stackable` 和 `max_stack`（預設 9999；不可堆疊時固定為 1）。這些是共用定義資料，不包含玩家持有數量或餘額。
- `GET/POST /api/v1/items`、`GET/PUT/DELETE /api/v1/items/{item_id}` 管理 Item Catalog；Currency 對應 `/api/v1/currencies` 與 `{currency_id}`。
- 每個領域使用獨立的 `app/domains/item_catalog` 和 `app/domains/currency_catalog` package。兩者共用現有 JWT、RBAC、Audit Logging 與 request transaction；成功異動與 Audit Log 同交易提交。
- Permission 分別為 `item:read/create/update/delete` 與 `currency:read/create/update/delete`。新 Permission 由 `python -m app.cli seed-rbac` 冪等建立；預設只包含於 Super Admin，不自動授予 Operator 或 Viewer。
- Item/Currency `code` 建立後不可透過 Update 修改。未來其他領域需要引用定義時，應建立明確關聯；如已被引用，應透過外鍵限制刪除。

## Phase 3C：Player Inventory

- Migration `20261215_08` 建立 `player_inventory` 與 `inventory_transactions`；既有 Item 會回填為可堆疊且 `max_stack=9999`。
- 每個 `player_inventory` row 代表一個堆疊；堆疊唯一鍵為 `(player_id, item_id, stack_index)`。操作數量上限為每次 10000；發放先填既有堆疊，再建立新堆疊。不可堆疊道具每列數量為 1。
- API：`GET /api/v1/players/{player_id}/inventory`、`GET .../inventory/items/{item_id}`、`GET .../inventory/history`，以及 `POST .../items/{item_id}/grant|remove|adjust`。操作需要 `operation_id` 和 `reason`；相同操作 ID 與內容重送會回傳原流水，不會重複異動。
- Permission：`inventory:read`、`inventory:grant`、`inventory:remove`、`inventory:adjust`。Seed 後預設只授予 Super Admin。
- 玩家列、道具列和背包堆疊以 PostgreSQL `SELECT FOR UPDATE` 序列化操作；背包變更、InventoryTransaction 流水及 Audit Log 共用 Request Transaction。InventoryTransaction 沒有一般更新/刪除 API，PostgreSQL Migration 另加 append-only Trigger。
- 使用 `INVENTORY_TEST_DATABASE_URL` 可啟用 PostgreSQL 併發測試；只接受名稱以 `_test` 結尾的專用測試資料庫，並在隔離 Schema 中執行。

## Phase 3D：Player Currency

- Migration `20261215_09` 新增 `player_currencies` 餘額表與 append-only `currency_transactions` 流水表。每組玩家/貨幣最多一筆餘額；餘額與金額 delta 使用非負約束及 BIGINT 整數儲存。Currency Definition 沒有精度欄位，本階段不使用浮點數。
- API：`GET /api/v1/players/{player_id}/currencies`、`GET .../currencies/{currency_id}`、`POST .../currencies/{currency_id}/grant|consume|adjust`、`GET .../currency-transactions`。單筆查詢與列表將尚未建立的餘額呈現為 0；列表含全部 Currency Definitions。
- 每個異動要求 UUID `operation_id` 與原因。完全相同的重送回傳既有流水；同 ID 不同內容回傳 409。grant/consume 的 amount 必須為正整數；adjust 使用非零正負 `amount_delta`。
- 變更只允許 active 玩家；增加貨幣只允許 active Currency Definition，已停用貨幣仍可扣除既有餘額。玩家列鎖定序列化同一玩家異動，也保護首次建立餘額列的競態。
- `PlayerCurrency`、`CurrencyTransaction` 與 Audit Log 在同一個 Request Transaction 提交；Audit Log 只記允許欄位。Permission：`player_currency:read/grant/consume/adjust`、`currency_transaction:read`，冪等 seed 建立後只自動授予 Super Admin。PostgreSQL Migration 對流水表安裝阻止 UPDATE/DELETE 的 Trigger。
- `CURRENCY_TEST_DATABASE_URL` 可啟用 PostgreSQL 專用併發測試，只接受名稱以 `_test` 結尾的資料庫，並在獨立 Schema 執行。

## Phase 3E：Synthetic Game Data

- 透過私有 CLI `python -m app.synthetic_data.cli` 生成，不新增公開 API。只使用既有 active Item/Currency Definitions，不建立或修改 Catalog。
- 執行前必須在本機 `.env` 明確設定 `APP_ENV=development` 或 `test`，並設 `SYNTHETIC_DATA_ENABLED=true`；預設環境為 production 且功能關閉。Production/其他環境會在連接資料庫前拒絕執行。
- 在專案 `.venv` 執行範例：`python -m app.synthetic_data.cli --players 100 --seed 42 --dataset-key demo-2026-01 --as-of 2026-12-15T00:00:00Z --dry-run`。確認後移除 `--dry-run` 寫入。固定 `seed`、`dataset-key`、`as-of` 可重現玩家、資產、交易 ID 與歷史時間。
- 同一 dataset key 已存在時拒絕重跑；需用新 key 建立另一組資料。Inventory/Currency/Audit 歷史具 append-only 保護，因此不提供資料列清理或覆寫；要清除整組資料請使用專用、可丟棄的開發/測試資料庫並整體重建，不能在共用資料庫中繞過 Trigger。
- 生成流程透過既有資產 Service 寫入資產、交易流水與 system Audit Log，並在一個 Database Transaction 一起提交；發生錯誤時整批 rollback。
- 測試：`pytest tests/synthetic_data -q`；不需要 Migration 或新增資料表。
