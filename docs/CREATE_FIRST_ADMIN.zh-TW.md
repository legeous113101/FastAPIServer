# 建立第一個管理員帳號

本專案沒有公開的管理員註冊 API。第一個管理員必須使用專案 CLI 建立；CLI 會以隱藏方式讀取密碼，並使用 Argon2 雜湊後儲存。

## 前置條件

請在專案根目錄（包含 `pyproject.toml` 的資料夾）操作，並先確認：

1. `.env` 已建立，`DATABASE_URL` 指向預期的 PostgreSQL 開發資料庫。
2. `.env` 中有 `JWT_SECRET_KEY`，且密鑰至少 32 個字元。若尚未設定，產生一組隨機密鑰：

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   將輸出的值填入 `.env` 的 `JWT_SECRET_KEY=`。不要把密鑰提交到 Git、貼到聊天或寫入文件。若 `.env` 已有有效密鑰，不要重新產生；更換密鑰會使現有登入 Token 失效。

3. PostgreSQL 正在運作，且 `.env` 的連線設定指向正確資料庫。
4. 專案套件已安裝。若尚未建立虛擬環境：

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e .
   ```

## 套用資料庫 Migration

第一次部署或資料庫尚未升級時，執行：

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```

版本應顯示 `20261213_04 (head)`。Migration 會新增 nullable 的 `admin_users.hashed_password` 欄位及 RBAC 相關資料表，不會刪除既有管理員。若資料庫已在最新版本，重複執行 `upgrade head` 不會重建資料表。

## 建立第一個管理員

```powershell
.\.venv\Scripts\python.exe -m app.cli create-admin
```

CLI 會依序詢問：

- `Username`：管理員登入名稱，最多 100 個字元，必須唯一。
- `Email`：有效的 Email，必須唯一。
- `Password` 與 `Confirm password`：輸入時不會顯示在畫面上。密碼需為 12 至 128 個字元，兩次輸入必須相同。

完成後會顯示建立成功訊息。明文密碼不會寫入資料庫；資料庫只儲存密碼雜湊。請自行使用密碼管理器保存密碼。

## 初始化 RBAC 並指定 Super Admin

建立管理員後，建立權限目錄與預設角色，再將唯一的初始 Super Admin 指派給剛建立的帳號：

```powershell
.\.venv\Scripts\python.exe -m app.cli seed-rbac
$username = Read-Host "剛建立的管理員 username"
.\.venv\Scripts\python.exe -m app.cli bootstrap-super-admin "$username"
```

`seed-rbac` 可重複執行，會確保預設 Permission 與系統角色權限正確。`bootstrap-super-admin` 重複指定同一位管理員可安全成功；若已有另一位 Super Admin，則會拒絕。一般 API 不能指派、移除或修改系統角色；系統角色也不允許由 API 修改權限。自訂角色可透過 RBAC API 管理。

如果收到 username 或 email 已存在的錯誤，請勿刪除資料庫記錄。若這是 migration 前已存在的管理員，為該帳號設定密碼：

```powershell
.\.venv\Scripts\python.exe -m app.cli set-admin-password YOUR_USERNAME
```

此指令只會更新指定管理員的雜湊密碼，並同樣要求輸入兩次密碼。

## Docker Compose 環境

先確認 `.env` 已包含 PostgreSQL 設定及有效的 `JWT_SECRET_KEY`，再啟動服務：

```powershell
docker compose up -d --build
docker compose exec api python -m app.cli create-admin
docker compose exec api python -m app.cli seed-rbac
$username = Read-Host "剛建立的管理員 username"
docker compose exec api python -m app.cli bootstrap-super-admin "$username"
```

Compose 會在啟動 API 前執行 migration。若管理員資料已存在但尚無密碼，可改用：

```powershell
docker compose exec api python -m app.cli set-admin-password YOUR_USERNAME
```

## 登入與驗證

開啟 `http://127.0.0.1:8000/docs`：

1. 展開 `POST /api/v1/auth/login`，輸入建立時使用的 username 和 password，執行登入。
2. 成功時會回傳 `access_token` 和 `token_type: bearer`。
3. 按 Swagger 頁面右上角 **Authorize**，貼上 `access_token`（不要自行加上 `Bearer `），確認授權。
4. 呼叫受保護的 AdminUser、Player 或 Document API。Access Token 預設 30 分鐘後過期，過期後重新登入即可。

`/health` 不需要 Token；其餘管理 API 都需要有效 Token。登入失敗時，未知 username 與錯誤 password 會回傳相同訊息。

## 常見問題

- **`JWT_SECRET_KEY` 缺少或太短**：補上至少 32 個字元的隨機密鑰，再重新執行 CLI。
- **資料庫連線錯誤**：確認 PostgreSQL 已啟動，並檢查 `.env` 的 `DATABASE_URL` 是否指向正確主機、連接埠與資料庫。不要把連線密碼貼到日誌或聊天。
- **找不到指定管理員**：先確認 username 拼字。`set-admin-password` 只更新既有管理員，不會建立新帳號。
- **登入回傳 401**：確認 username、password 與服務使用的資料庫一致；migration 前存在的帳號需先執行 `set-admin-password`。
- **CLI 回報 email 或唯一欄位衝突**：先確認資料庫中是否已有同一個管理員，不要為了解決衝突直接刪除資料。
