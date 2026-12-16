# 前端 API 整合契約

本文件整理管理後台前端與目前 FastAPI 的登入、權限、錯誤及玩家資產操作方式。

## API 位址

- 本機開發 API：`http://localhost:8000/api/v1`
- Swagger UI：`http://localhost:8000/docs`
- 健康檢查：`GET http://localhost:8000/health`

前端開發伺服器建議使用 `/api` proxy 轉送到 API，避免將環境網址散落在頁面程式碼中。正式環境應由 HTTPS 網域或反向代理提供 API。

## 登入及登入者資訊

### 登入

`POST /auth/login`

Request：

```json
{
  "username": "demo-operator",
  "password": "由展示環境提供的密碼"
}
```

成功時回傳：

```json
{
  "access_token": "...",
  "token_type": "bearer"
}
```

目前沒有 Refresh Token。前端應在記憶體保存 Access Token，呼叫受保護 API 時加入：

```http
Authorization: Bearer <access_token>
```

頁面重新整理後需重新登入。不要把 Token 放進 URL、錯誤訊息或一般日誌。

### 取得目前管理員及權限

`GET /auth/me`

需帶 Bearer Token。回傳登入管理員的公開資料及所有角色合併後的有效權限：

```json
{
  "id": "管理員 UUID",
  "username": "demo-operator",
  "email": "operator@example.com",
  "permission_codes": ["player:read", "inventory:read"]
}
```

前端可用 `permission_codes` 顯示或停用對應選單、按鈕。這只影響操作體驗；每個 API 的實際授權仍由伺服器 RBAC 執行。無權限請求會回傳 `403`。

## 玩家資料

目前可查詢、建立、刪除、停權及解除停權玩家。`PUT /players/{player_id}` 尚未啟用，因此前端不要提供修改玩家 nickname、level 等遊戲內資料的表單。

## 道具及貨幣異動

下列操作都要求客戶端提供 UUID `operation_id`：

- Inventory grant / remove / adjust：`operation_id`、數量或數量差額、`reason`
- Player currency grant / consume / adjust：`operation_id`、金額或金額差額、`reason`

每次使用者確認一筆新操作時，前端先產生一個 UUID，並將 UUID 與完整 Request Body 一起保留到操作結果明確為止。

- 收到成功回應：顯示伺服器回傳的交易紀錄及餘額資訊。
- 發生逾時或連線中斷、無法判斷結果：以**完全相同的 operation_id 和 Request Body** 重送同一操作。服務會將相同操作識別為重試並回傳原交易，不會再次異動餘額。
- 同一 `operation_id` 被用於不同內容：伺服器回 `409`。不要自動換一個新 ID 重送；先提示衝突並讓管理員確認交易歷史。
- 使用者要開始另一筆操作時：產生全新的 `operation_id`。

不要在每次 HTTP 重試時重新產生 `operation_id`。這會讓伺服器把重送誤判為新交易。

## 錯誤回應

一般錯誤使用 JSON 的 `detail` 欄位。前端應按 HTTP Status Code 呈現，不要依賴錯誤訊息字串判斷流程：

| Status | 前端處理 |
| --- | --- |
| `400` | 顯示業務規則錯誤，保留表單內容 |
| `401` | 清除記憶體中的 Token，導回登入頁 |
| `403` | 顯示權限不足，不清除登入狀態 |
| `404` | 顯示資料不存在或已被移除 |
| `409` | 顯示資料／操作衝突，避免自動重送新操作 |
| `422` | 顯示欄位驗證錯誤；FastAPI 的 `detail` 是驗證錯誤陣列 |
| `500` | 顯示通用錯誤及可重試提示，不顯示伺服器內部細節 |

非 JSON 回應或網路錯誤也要有通用訊息；不得直接把未處理的例外堆疊顯示給訪客。

## 公開展示環境

公開 Demo 應使用獨立資料庫與權限有限的展示管理員帳號，不提供註冊或 Super Admin 權限。資產異動操作需顯示目標玩家、道具／貨幣、數量及原因，並要求確認後才送出。展示資料應能定期重置。
