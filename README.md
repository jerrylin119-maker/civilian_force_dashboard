# 🚒 民力科業務知識動態看板
> **Civilian & Volunteer Force Division Management & Knowledge Portal**  
> 基於 Python (Streamlit + SQLite) 開發的民力科業務推動、知識傳承與最新異動重點動態看板。

---

## 🌟 系統亮點特色

1. **5 大業務分類分頁**：
   - 【🚒 義消業務】（承辦：廖昱翔科員、林威宇小隊長）
   - 【🎁 義消福利】（承辦：陳怡忻分隊長）
   - 【💰 補捐助業務】（承辦：廖昱翔科員、林威宇小隊長）
   - 【🎯 訓練業務】（承辦：尤仁宏秘書）
   - 【🌟 其他推動業務】（彈性自訂）
   - 【📊 全部總覽】（全域動態與宣導通報）
2. **⚠️ 最新異動重點動態高亮**：
   - 包含中程計畫核銷期程、消防衣帽鞋 11 月驗收配發、116 年健檢專案（每年 300 名額）、補捐助範例顏色區別更新等。
3. **無痛 Excel 式線上即時編輯 (`st.data_editor`)**：
   - 承辦人在 Streamlit Secrets 設定 `admin_password` 後，才能開啟「科內維護模式」，於表格雙擊修改文字、承辦人或最新異動，點擊「儲存」一鍵批次同步至 SQLite。未設定時維護模式停用。
4. **💰 補捐助專案管理與顏色標記指引**：
   - 義消申請縣府及鄉鎮公所補助案件管制作業，申請範例隨時間更新並以顏色區別。
5. **完整 SOP 知識庫與雲端系統超連結**：
   - 整合義消專長資料庫、福利互助系統、補捐助系統、鳳凰數位學習網等線上管道。

---

## 🚀 本地快速啟動指引

### 步驟 1：安裝 Python 套件
```bash
pip install -r requirements.txt
```

### 步驟 2：啟動看板
```bash
streamlit run app.py
```
*(Windows 下可直接雙擊 `run.bat` 自動開啟)*

瀏覽器網址：`http://localhost:8501`

義消單位的統一登入在首頁左側欄最上方（登入框下面是網站說明，主畫面內容不變），也可以只開登入頁：`http://localhost:8501/?view=portal`。設定方式見下方「義消系統統一登入」。

---

## 🐙 上架 GitHub 與 Git 隨時更新教學

### 第一次上傳至 GitHub 步驟：
1. 在 GitHub 上建立一個新的儲存庫（Repository），例如命名為 `civilian_force_dashboard`（設為 Public 或 Private 皆可，**不要**勾選 Initialize with README）。
2. 在本機專案目錄下開啟終端機（PowerShell / CMD），依序執行以下指令：
```bash
# 初始化 Git 儲存庫
git init

# 將所有專案檔案加入版本控制
git add .

# 建立初次提交
git commit -m "feat: 初次發布民力科業務知識動態看板"

# 將預設分支命名為 main
git branch -M main

# 連結遠端 GitHub 儲存庫（請將 YOUR_USERNAME 與 REPO_NAME 替換成您的 GitHub 網址）
git remote add origin https://github.com/YOUR_USERNAME/civilian_force_dashboard.git

# 推送至 GitHub
git push -u origin main
```

---

### 日後「隨時一鍵更新到 GitHub」指令：
當您在本地修改完程式碼、新增 SOP 或更新資料後，只需在終端機執行：
```bash
git add .
git commit -m "update: 更新民力科業務知識與最新異動"
git push
```
*(亦可直接點擊專案目錄下的 `git_push.bat` 自動提交並推送！)*

---

### 從 GitHub 同步最新版本至本機：
```bash
git pull
```
*(亦可直接點擊 `git_pull.bat` 自動拉取最新版本！)*

---

## 🔐 科內維護模式說明
- **沒有預設密碼。** 未在 Secrets 設定 `admin_password` 時，維護模式停用，畫面上會說明原因。
- **設定管理密碼**：
  - 前往 Streamlit Cloud → 你的 App → **Settings → Secrets**，貼上：
    ```toml
    admin_password = "請改成你自己的高強度密碼"
    ```
  - 本機開發則在專案根目錄建立 `.streamlit/secrets.toml`（此檔已列在 `.gitignore`，不會被上傳）：
    ```toml
    admin_password = "請改成你自己的高強度密碼"
    ```
  - 設定後重新整理，側邊欄才會出現密碼欄，並只用這組密碼登入。
- 登入後可於側邊欄或分頁使用：
  1. **Excel 式線上即時編輯**
  2. **新增業務項目**
  3. **單筆詳細維護與刪除**
  4. **資料庫一鍵重設為官方清單**

---

## 🔐 義消系統統一登入

各分隊、大隊以後從這個網站登入一次，再按按鈕前往其他系統。這一頁的登入，和補捐助「案件登錄」的帳號是兩套，互不取代。補捐助仍用原本的單位帳號。

還沒做完下面的設定時，網站一樣開得起來：

- 沒有 Google 登入設定時，畫面上不會出現「用 Google 帳號登入」。
- 沒有帳號試算表設定時，帳號密碼欄會改顯示「尚未設定完成」。
- 沒有下方的共用密鑰時，人可以登入，但「進入其他系統」的按鈕是灰色的，並會說明原因。
- 訓練系統網址還沒填時，只有那一個按鈕是灰色的，另外兩個仍可按。

請把所有密碼、金鑰都填在 Streamlit 的 Secrets，不要寫進這個專案、不要傳群組。本機測試用的檔案是 `.streamlit/secrets.toml`，這個檔已經被排除，不會被上傳。

這次只做「入口」。按鈕會帶一張大約 15 分鐘有效的通行證過去。專長資料庫、評核系統、訓練系統要另外裝上同一套檢查方式之後，才會自動變成已登入。在那之前，按鈕仍會打開那些網站。

### 您要做的事（依順序）

1. 服務帳戶沿用補捐助已經放在 `[case_registry.service_account]` 的那一組即可，不必再複製一把私鑰。只有想用另一組時才另外填 `GOOGLE_SERVICE_ACCOUNT`。
2. 把「義消專長資料庫」的帳號試算表，以「檢視者」共用給這個服務帳戶的 `client_email`。
3. 「義消系統統一登入對照表」也以「檢視者」共用給同一個 `client_email`。
4. 自己準備一長串亂碼，當作三個系統之間的共用密鑰。
5. 有訓練系統網址時再填上。沒有可以先略過。
6. Google 登入可以最後做。沒做之前，各單位先用原本的帳號密碼。

### 密鑰名稱（只列名稱，請自行填值）

下面每一個名稱都是 Secrets 裡的名字。引號裡不要照抄說明文字。

| 名稱 | 用在哪裡 | 沒填會怎樣 |
|---|---|---|
| `admin_password` | 科內維護模式 | 維護模式關閉 |
| `github_pat` | 交辦事項、留言、業務內容等資料備份到 GitHub。金鑰要用專案擁有者帳號建立，並給這個專案 Contents 的 Read and write 權限 | 不備份，網站重啟後，沒備份到的資料會消失。維護模式上方會顯示紅字提醒 |
| `[case_registry]` 的 `backend`、`spreadsheet_id`、`worksheet` | 補捐助案件登錄 | 案件登錄整頁不出現 |
| `[case_registry.service_account]` | 案件登錄用的服務帳戶。統一登入沒有另外填 `GOOGLE_SERVICE_ACCOUNT` 時，也用這組讀試算表 | 案件登錄整頁不出現。統一登入若也沒有另一組服務帳戶，帳號密碼與 Google 對照都無法使用 |
| `[suggestions]` 的 `anthropic_api_key`（`model` 可不填） | 建議修正的文字整理 | 仍可送出原文，只是沒有整理 |
| `GOOGLE_SERVICE_ACCOUNT` | 可不填。已有 `[case_registry.service_account]` 就不必再貼第二把私鑰。有填而且有效時，統一登入優先用這一組 | 改用 `[case_registry.service_account]`。兩組都沒有時，帳號密碼登入與 Google 對照都無法使用 |
| `ACCOUNT_SHEET_ID` | 義消專長資料庫帳號試算表的 ID。這份表要以「檢視者」共用給實際採用的服務帳戶的 `client_email` | 不能用帳號密碼登入 |
| `ACCOUNT_HASH_SCHEME` | 可不填。不填即 `pbkdf2_sha256_260000_bytes` | 用預設演算法 |
| `SSO_MAP_SHEET_ID` | 「義消系統統一登入對照表」的 ID。這份表也要以「檢視者」共用給同一個服務帳戶的 `client_email` | 不能用 Google 帳號登入；帳號密碼仍可用 |
| `SSO_SHARED_SECRET` | 跳到其他系統時的共用密鑰 | 登入可以，跳轉按鈕停用 |
| `SSO_TARGET_TRAINING_URL` | 116 年義消訓練管制系統的網址 | 只有訓練那個按鈕停用 |
| `[auth]` 的 `redirect_uri`、`cookie_secret`、`client_id`、`client_secret`、`server_metadata_url` | 「用 Google 帳號登入」 | 不顯示 Google 按鈕 |

帳號密碼的貼法範例（請換成自己的值，不要把真的金鑰存進 Git）。這些名字要寫在最外層，不要寫進 `[auth]` 裡面。`[auth]` 請單獨放在最後面；寫在它下面的名字會被算進 Google 登入，系統就會找不到。

```toml
GOOGLE_SERVICE_ACCOUNT = """這裡貼上服務帳戶 JSON 整份內容"""
ACCOUNT_SHEET_ID = "試算表網址 /d/ 與 /edit 中間那一串"
SSO_MAP_SHEET_ID = "對照表網址 /d/ 與 /edit 中間那一串"
SSO_SHARED_SECRET = "請換成很長的亂碼，以後三個系統都填同一串"
SSO_TARGET_TRAINING_URL = "https://script.google.com/macros/s/請換成訓練系統/exec"

[auth]
redirect_uri = "https://civilianforcedashboard.streamlit.app/oauth2callback"
cookie_secret = "換成您的長亂碼"
client_id = "換成用戶端 ID"
client_secret = "換成用戶端密鑰"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

`ACCOUNT_HASH_SCHEME` 只有在專長資料庫以後改了密碼演算法才要填。目前正確的值是 `pbkdf2_sha256_260000_bytes`（PBKDF2-SHA256、26 萬次、鹽值是十六進位）。

### 帳號試算表怎麼共用

1. 打開義消專長資料庫使用的那份 Google 試算表，確認有一個分頁叫「系統帳號備份」。
2. 會用到的欄位是：帳號、所屬單位、角色、顯示名稱、狀態、密碼雜湊、密碼鹽值。欄位順序可以不同，多出來的欄沒關係。
3. 「狀態」必須正好是「啟用」才登得進去。停用的帳號會被當成密碼錯誤。
4. 名為「加密密碼(管理員查看用)」的欄，這個網站完全不讀。請繼續不要把那一欄的內容外傳。
5. 按「共用」，加入服務帳戶的 email（JSON 裡的 `client_email`，樣子像 `某某@某某.iam.gserviceaccount.com`），權限選「檢視者」。統一登入若沿用 `[case_registry.service_account]`，就共用給那一組的 `client_email`。帳號試算表（`ACCOUNT_SHEET_ID`）和對照表（`SSO_MAP_SHEET_ID`）都要這樣共用，權限都是「檢視者」。

登入之後只分成三種：單位（只進自己的單位）、大隊（可進該大隊各單位）、民力科（可進全部）。角色欄可以寫中文句子，系統只看裡面有沒有這幾個字：

- 有「管理」、「民力科」，或英文 admin（例如「科內管理者（可看全部）」）→ 民力科
- 有「大隊」，或英文 battalion → 大隊
- 其他（「承辦人」「單位」或英文 unit）→ 單位

另外兩種情況也算數：帳號 ID 是 `admin` 的是民力科；單位名稱結尾是「義消大隊」，或專長資料庫帳號表的角色本身是大隊，就算對照表角色空白，也看成大隊。

### 統一登入對照表（給 Google 帳號用）

這份表若已經建好，不必重做，只要確認分頁名稱和下面的標題，再以「檢視者」共用給服務帳戶。還沒有的話，新建一份，建議名稱「義消系統統一登入對照表」。兩個分頁的名稱要一字不差。多出來的欄沒有關係，順序也可以不同。

分頁「單位」，標題為：

`帳號ID`、`專長資料庫單位名稱`、`資料連結表單位名稱`、`所屬大隊`、`角色`、`備註`

這一頁沒有「狀態」欄。沒有寫停用，就當作可以使用。`備註` 或 `角色` 裡出現「停用」（例如測試帳號 test_battalion）時，這個帳號不能登入。`帳號ID` 要和專長資料庫「系統帳號備份」的「帳號」相同，例如 `ttfd012`。登入單位以「專長資料庫單位名稱」為準，「資料連結表單位名稱」只是對照，不拿來登入。

分頁「信箱」，標題為：

`Email`、`帳號ID`、`單位名稱`、`角色`、`啟用`、`來源欄位`、`備註`

每一個要用 Google 登入的人加一列。Email 大小寫不拘。同一個 `帳號ID` 可以填好幾個信箱。`啟用` 請填「是」（也接受「啟用」、TRUE、Y、1）。空白、否、停用都不能用，畫面會顯示：

「此 Google 帳號尚未登記，請與業務科聯繫，方能使用Google帳號登入」

然後請他按「登出這個 Google 帳號」。沒有出現在表上的信箱，也是這句話。

這份試算表以「檢視者」共用給同一個服務帳戶。把試算表 ID 填進 `SSO_MAP_SHEET_ID`。

### 設定「用 Google 帳號登入」

這一段做完之前，按鈕不會出現，不影響其他功能。

1. 用可以管理的 Google 帳號打開 [Google Cloud 控制台](https://console.cloud.google.com/)。
2. 上方選擇專案。沒有的話新建一個，名稱例如「臺東縣消防局民力系統」。
3. 左側搜尋「Google Auth Platform」（Google 驗證平台）。
4. 進入「品牌」（Branding）：
   - 應用程式名稱填「臺東縣消防局民力運用及訓練科」。
   - 使用者支援電子郵件選自己的信箱。
   - 授權網域填 `streamlit.app`。
   - 按儲存。
5. 進入「目標對象」（Audience）：
   - 若要選使用者類型，選「外部」。
   - 找到發布狀態。新應用程式一開始是「測試中」，只有被加進測試人員的信箱能登入。
   - 按「發布應用程式」（Publish app），把狀態改成「正式版」（In production）。
   - 沒有改成正式版之前，各單位的 Google 帳號會被 Google 擋下來。
6. 進入「用戶端」（Clients）→「建立用戶端」：
   - 應用程式類型選「網頁應用程式」。
   - 名稱隨意，例如「民力看板」，單位不會看到這個名稱。
   - 「已授權的 JavaScript 來源」可以略過。
   - 「已授權的重新導向 URI」按新增，貼上下面這一整行，不能多空白、不能少 `https`：
     `https://civilianforcedashboard.streamlit.app/oauth2callback`
   - 若也要在自己的電腦試，可再加一行：`http://localhost:8501/oauth2callback`
   - 按建立。
7. 畫面上的「用戶端 ID」和「用戶端密鑰」只貼到 Secrets，不要貼到文件或群組。
8. 另想一串至少 32 個英數的亂碼，當作 `cookie_secret`。不要用生日、不要用 119。
9. 打開 Streamlit Cloud → 這個 App → Settings → Secrets，把下面這段加在檔案最後（前面如果已經有其他設定，不要把那些名字移到 `[auth]` 下面）：

```toml
[auth]
redirect_uri = "https://civilianforcedashboard.streamlit.app/oauth2callback"
cookie_secret = "換成您的長亂碼"
client_id = "換成用戶端 ID"
client_secret = "換成用戶端密鑰"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

10. 儲存後等待網站重新啟動。首頁出現「用 Google 帳號登入」就代表這一段完成。
11. `server_metadata_url` 就用上面那一行，不必改。`redirect_uri` 必須和 Google 裡填的完全一樣。

登出時，若是用 Google 進來的，會一併清掉這個分頁的 Google 登入；若是用帳號密碼進來的，只會清掉這次的義消登入，不會動到補捐助案件的登入。

### 給接手串接其他系統的人：通行證怎麼驗

單位按下按鈕時，網址後面會多 `?sso=`（網址原本就有問號時改成 `&sso=`）。值是一張短效通行證，從畫面產生連結起 900 秒（15 分鐘）內有效，每次重新整理都會換新的。請不要把這個網址轉傳給別人。

三個目的地：

- 義消專長資料庫：`https://ttfd-volunteer.streamlit.app/義消專長資料庫`（直接進入專長資料庫頁面）
- 義勇消防組織業務自主評核：`https://volunteerassessment.streamlit.app/`
- 116 年義消訓練管制系統：Secrets 的 `SSO_TARGET_TRAINING_URL`

Streamlit 的另外兩個網站，把本專案的 `sso.py` 原樣複製過去，用同一個 `SSO_SHARED_SECRET` 呼叫 `verify_token(密鑰, 網址上的 sso)`。成功會得到帳號、單位、角色、大隊、到期時間。角色只有 `unit`（單位）、`battalion`（大隊）、`admin`（民力科）。

格式（中間恰好一個英文句點）：

```text
base64url(JSON) . base64url(HMAC-SHA256(密鑰, 前面那段 base64url 字串))
```

簽章的輸入是「句點左邊那串字」本身，不是解開後的 JSON。先核對簽章，過了再解 JSON。

JSON 規則，必須完全一致：

1. 鍵的順序固定為 `acct`、`unit`、`role`、`battalion`、`exp`、`nonce`、`iss`。不要依字母重排。
2. 中間不要空白。中文維持原字，不要寫成 `\uXXXX`。
3. `exp` 是數字（Unix 秒），不是字串。值是簽發當下的整數秒加 900。
4. `iss` 固定是 `portal`。
5. `acct`、`unit`、`role`、`battalion`、`nonce` 都是字串。沒有的單位或大隊用空字串 `""`，不要用 null。
6. base64url 使用 `-` 和 `_`，並且去掉尾端的 `=`。驗的時候若看到 `+`、`/` 或 `=`，直接拒絕。

時間：收到的當下若已超過 `exp` 加 30 秒，視為過期。若 `exp` 比現在還晚超過 900＋30 秒，也拒絕。30 秒是兩邊時鐘可能有的誤差。

對答案用的例子（這組密鑰是假的，只用來確認程式寫對，不能拿去當正式密鑰）：

- 密鑰：`sso-test-secret`
- JSON：`{"acct":"demo-unit","unit":"臺東分隊","role":"unit","battalion":"臺東大隊","exp":1893456000,"nonce":"n-test-vector-1","iss":"portal"}`
- 通行證：

```text
eyJhY2N0IjoiZGVtby11bml0IiwidW5pdCI6IuiHuuadseWIhumaiiIsInJvbGUiOiJ1bml0IiwiYmF0dGFsaW9uIjoi6Ie65p2x5aSn6ZqKIiwiZXhwIjoxODkzNDU2MDAwLCJub25jZSI6Im4tdGVzdC12ZWN0b3ItMSIsImlzcyI6InBvcnRhbCJ9.uoEucRWMk3W5iJZtnuiwzE79Yd6_dQnyiPkOg1zHyW4
```

Google Apps Script 請用下面的函式。`Utilities.base64EncodeWebSafe` 會在尾端加上 `=`，一定要刪掉，否則和上面的例子對不起來。`Utilities.computeHmacSha256Signature` 的第一個參數傳「左邊那段字串」，第二個參數傳密鑰；兩者都當 UTF-8。

```javascript
var SSO_KEYS = ["acct", "unit", "role", "battalion", "exp", "nonce", "iss"];

function ssoBase64Url(bytes) {
  return Utilities.base64EncodeWebSafe(bytes).replace(/=+$/g, "");
}

function ssoBase64UrlDecode(text) {
  var pad = text.length % 4 === 0 ? "" : "====".slice(text.length % 4);
  return Utilities.base64DecodeWebSafe(text + pad);
}

function ssoCanonicalJson(claims) {
  var ordered = {};
  SSO_KEYS.forEach(function (key) { ordered[key] = claims[key]; });
  return JSON.stringify(ordered);
}

function ssoSign(secret, claims) {
  var payload = ssoBase64Url(Utilities.newBlob(ssoCanonicalJson(claims)).getBytes());
  var mac = Utilities.computeHmacSha256Signature(payload, secret);
  return payload + "." + ssoBase64Url(mac);
}

function ssoVerify(secret, token, nowSeconds) {
  var parts = String(token || "").split(".");
  if (parts.length !== 2 || !parts[0] || !parts[1]) throw new Error("格式錯誤");
  if (/[+/=]/.test(parts[0] + parts[1])) throw new Error("格式錯誤");
  var expect = ssoBase64Url(Utilities.computeHmacSha256Signature(parts[0], secret));
  if (expect !== parts[1]) throw new Error("簽章不符");
  var json = Utilities.newBlob(ssoBase64UrlDecode(parts[0])).getDataAsString("UTF-8");
  var claims = JSON.parse(json);
  if (SSO_KEYS.join() !== Object.keys(claims).join()) throw new Error("欄位不正確");
  if (claims.iss !== "portal") throw new Error("簽發者不符");
  if (["unit", "battalion", "admin"].indexOf(claims.role) < 0) throw new Error("角色不符");
  var now = nowSeconds || Math.floor(Date.now() / 1000);
  if (typeof claims.exp !== "number" || now > claims.exp + 30) throw new Error("已過期");
  if (claims.exp > now + 210) throw new Error("效期異常");
  return claims;
}
```

用上面的假密鑰呼叫 `ssoSign`，或把那張通行證丟進 `ssoVerify`（現在時間請傳小於 `1893456000` 的秒數，否則會因為過期被拒），結果必須和例子完全相同。
