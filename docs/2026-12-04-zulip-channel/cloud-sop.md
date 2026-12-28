# nanobot Zulip Cloud 設定與維護 SOP

已建立 `nanobot` 專用 Generic bot。下載的 `~/Downloads/nanobot-zuliprc` 權限為 `600`，`GET /api/v1/users/me` 已確認憑證有效。正式 Zulip 由獨立 LaunchAgent 常駐。

## 開啟瀏覽器與下載憑證

1. 依[專案瀏覽器規則](../../AGENTS.md)用 `brave-devtools` MCP 開啟 Brave Beta，找到 `example.zulipchat.com` 分頁。需要登入時，由 Bot 擁有者在 Brave 完成登入。
2. 在 Zulip 開啟 **Personal settings → Bots → Your bots**，確認 `nanobot` 是啟用中的 **Generic bot**。需要查找其他擁有者的 Bot 時用 **All bots**。已存在的 `nanobot` 沿用原帳號。如需重建，先確認原 Bot 狀態與擁有者，再經操作者核准建立專用 Generic bot。
3. 使用 `nanobot` 那一列的下載 `zuliprc` 按鈕。若 Downloads 已有同名檔，Brave 可能存成 `zuliprc (1)`。先在本機用 INI parser 核對 `[api]` 的 `site`、`email` 和 `key` 是否符合用途，輸出只回報核對結果。將新檔存成 `~/Downloads/nanobot-zuliprc`，設成 `600`。如果目的檔已存在，先確認是哪一次下載，避免覆蓋仍在使用的憑證。
4. 從檔案讀取 Basic Auth 資料，呼叫 `GET /api/v1/users/me`。確認 HTTP `200`、`is_bot` 為真，身分符合 nanobot。API key 留在權限受限的本機檔案與設定內。 [Zulip Bot 管理](https://zulip.com/help/manage-a-bot)

## 設定隔離試行環境

1. 準備一個啟用中的私有頻道，關閉歷史共享，只加入操作者與 `nanobot` Bot。確認 Bot 只訂閱這一個頻道。從頻道連結或訂閱 API 記下數字 Stream ID，從實際發送測試訊息的帳號個人資料或 API 確認數字 User ID。
2. 試行操作者先建立 `nanobot-test-a` 和 `nanobot-test-b`。用合成文字建立即可。唯讀 preflight 會核對 Topic 已存在，並比對伺服器上的完整拼法。
3. 使用獨立的 nanobot home、workspace、Session 資料和未占用的 loopback gateway port。以 **Settings → Channels → Zulip** 或隔離 `config.json` 設定 `channels.zulip`。設定檔與備份一律給擁有者讀寫權限。模型使用隔離實例可用的 Magpie 設定。啟動前核對 shell、外部 MCP、共享記憶整併與 tracing 均已停用，並檢查實際載入的 tools、skills 和 workspace。

| 設定欄位 | 填入值 |
|---|---|
| `site`、`botEmail`、`apiKey` | 由下載檔的 `[api]` 區段取得 `site`、`email`、`key` |
| `streamId` | 私有頻道的數字 ID |
| `allowFrom` | 只有一個項目，填操作者數字 User ID 的字串 |
| `topicBindings` | `{"test-a":"nanobot-test-a","test-b":"nanobot-test-b"}`。左側是固定 binding ID，右側是 Zulip 的確切 Topic 名稱 |
| `enabled` | preflight 時填 `false`，確認試行範圍後才在隔離實例啟用 |

在專案根目錄執行唯讀 preflight。`zulip_config` 是隔離設定檔的絕對路徑。成功訊息為 `Zulip preflight passed: dedicated bot, protected private stream, and exact topic bindings.`。此步只驗證 Bot、訂閱、成員和 Topic，尚未註冊事件佇列或發訊息。

```bash
mise exec -- current/.venv/bin/python -m nanobot.channels.zulip.preflight \
  --config "$zulip_config"
```

## 驗收兩個 Topic

1. preflight 通過且操作者同意發送合成測試訊息後，把隔離設定的 `channels.zulip.enabled` 改成 `true`，並明確設定 `channels.websocket.enabled: false`，避免占用預設 WebUI 埠。`zulip_home` 是隔離 home 的絕對路徑，`zulip_port` 是選定的隔離 gateway port。看到 `Zulip event queue ready` 後再發訊息。

   ```bash
   mise exec -- current/.venv/bin/nanobot --home "$zulip_home" gateway \
     --foreground --config "$zulip_config" --port "$zulip_port"
   ```

2. 由 `allowFrom` 中的操作者在 Brave 的兩個 Topic 分別送不同的合成測試碼。每則應在原 Stream、原 Topic 收到 Bot 的一則最終回覆。用 Zulip 顯示或唯讀 API 核對 Stream ID、Topic、發送者及訊息 ID。
3. 用相同隔離 home、設定和 binding ID 重啟 gateway。等事件佇列就緒，再分別請 Bot 回想測試碼。兩個 Topic 應各自取回自己的內容。若有訊息遺失、重複或出現在別的 Topic，暫停試行並查明原因。
4. 收工時停止隔離 gateway，保留實際驗收結果。回退時停用該實例的 Zulip channel 並確認 poller 已停止。既有 Zulip 訊息和 Session 保留。

2026-12-04 使用關閉歷史共享的私有 Stream `nanobot-test`（`661629`）試行。唯讀 API 確認成員只有操作者與專用 Bot。兩個 Topic 的測試都透過 Magpie 使用 Devin SWE-2.1。以下為 Zulip API 讀回的訊息 ID。

| Topic | 寫入測試碼的訊息與回覆 | 重啟後回想的訊息與回覆 |
|---|---|---|
| `nanobot-test-a` | `646118887`、`646118921` | `646119100`、`646119134` |
| `nanobot-test-b` | `646118897`、`646118920` | `646119113`、`646119133` |

兩個 Topic 均在原 Stream、原 Topic 收到一次正確回覆。重啟後各自取回自己的測試碼。SQLite 讀回兩筆不同的操作者、Stream 與 Topic Session 鍵。

### 快照 `5ff8b02d` 更新後複驗

2026-12-04 在同一私有 Stream 以新的隔離資料目錄通過唯讀 preflight、Cloud 佇列註冊和雙 Topic 收發。重啟隔離 gateway 後，兩邊各自回傳原測試碼。Zulip API 確認每組只有一則原 Topic 回覆，SQLite 確認兩個獨立 Session。

| Topic | 寫入測試碼的訊息與回覆 | 重啟後回想的訊息與回覆 |
|---|---|---|
| `nanobot-test-a` | `646128010`、`646128125` | `646128236`、`646128270` |
| `nanobot-test-b` | `646128021`、`646128135` | `646128248`、`646128272` |

複驗後已停止隔離 poller 並清除臨時憑證副本。正式 gateway 健康，Zulip channel 維持停用。

## 常駐啟用與停用

`~/Library/LaunchAgents/local.nanobot.zulip.plist` 在登入 macOS 時啟動獨立 gateway，程序退出時由 `launchd` 重啟。設定、workspace、Session 與日誌位於 `state/zulip/`。健康檢查使用 `127.0.0.1:18767/health`。WebUI 和 shell 在這個實例停用。MCP 開放 Brave DevTools 的五項工具 `list_pages`、`new_page`、`take_snapshot`、`take_screenshot` 和 `close_page`，以及唯讀的 `weather_forecast`。Bot 只處理私有 `nanobot-test` 的兩個已綁定 Topic，且只接受設定中的操作者。

- 驗收時確認 `launchctl print "gui/$(id -u)/local.nanobot.zulip"` 顯示執行中，並確認 `state/zulip/gateway.stderr.log` 有當次啟動的 `Zulip event queue ready`。2026-12-04 的真實回覆 ID 為 `646129365`。透過 `launchd` 重啟後，已確認新程序再次註冊佇列。
- 暫停時執行 `launchctl bootout "gui/$(id -u)/local.nanobot.zulip"`。若要跨登入保持停用，再執行 `launchctl disable "gui/$(id -u)/local.nanobot.zulip"`。恢復前先跑 preflight，必要時執行 `launchctl enable "gui/$(id -u)/local.nanobot.zulip"`，再用 `launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.nanobot.zulip.plist"` 啟動。

### 從 Zulip 派工

目前只在 `nanobot-test-b` 啟用。由已設定的操作者輸入 `/devin <純文字任務>` 或 `/omp <純文字任務>`。每筆最多 2000 字，兩個命令共用單筆執行限制。Bot 核對發訊者、私有頻道和 Topic 後，只將命令內的文字交給 `acpx-dispatch`。Devin 使用 `swe-2.1`，OMP 使用 `magpie/codex/gpt-6.2-sol`，兩者都使用 `persona-text` 和 `fresh`。取得結果後，Bot 重新核對路由並在原 Topic 回報。失敗回報後，先查本機日誌確認狀態，再決定是否重送。

`channels.zulip.devinTopicBinding` 和 `channels.zulip.ompTopicBinding` 分別指定允許派工的 binding ID，目前都設定為 `test-b`。停用時移除對應欄位或填空字串，再依本節重啟並核對健康檢查及新事件佇列。

實測 `ZB-DEVIN-31D4` 通過。原 Topic 收到 Devin `swe-2-1-medium` 的 `ZULIP-DEVIN-47` 及派送回執。隔離回歸涵蓋錯誤 Topic、未授權發訊者、重複事件和派送失敗回報。 [測試請求](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646936262) · [同 Topic 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646936308)

實測 `ZB-OMP-7F26` 通過。原 Topic 收到 OMP 的 `ZULIP-OMP-61` 及派送回執。 [測試請求](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646937769) · [同 Topic 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646937799)

同一 Topic 也開放 `/codex <純文字任務>`，沿用上述字數與單筆執行限制，固定使用 `gpt-6.2-sol`。停用鍵為 `channels.zulip.codexTopicBinding`。實測 `ZB-CODEX-592C` 收到原文 `ZULIP-CODEX-71` 與派送回執。 [同 Topic 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646938481)

同一 Topic 也開放 `/claude <純文字任務>`，沿用字數和單筆限制。派送使用登入 shell 預設的 Claude personal CLI、`opus`、`--restricted`、空工具清單與 `--strict-mcp-config`。子程序以本機執行身分補上 `USER`。停用鍵為 `channels.zulip.claudeTopicBinding`。實測 `ZB-CLAUDE-19F2` 收到原文 `ZULIP-CLAUDE-74` 與 Claude session ID。 [同 Topic 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646938654)

同一 Topic 也開放 `/kirocrew <純文字任務>`，共用字數與單筆限制。它使用目前 5579 `active-release` 的 KiroCrew OMP Lab，固定 `codex/gpt-6.2-sol`，每次啟動獨立 Seatbelt Session，停用 bash、MCP 和擴充功能。原 Topic 收到 `KREW-ZULIP-45` 及 Lab session ID。停用鍵為 `channels.zulip.kirocrewTopicBinding`。 [同 Topic 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647169135)

隔離負向複驗要求 Lab 執行無害 shell 命令計算隨機字串的雜湊。Lab 回覆 `NO-SHELL`，未回傳雜湊。派工子程序從本機預設 OMP profile 讀取 Magpie 憑證，由 KiroCrew 的模型 relay 代送；隔離 OMP 程序只使用 relay 提供的憑證。

### 從 Zulip 查即時天氣

直接在已綁定的 Topic 詢問地點的天氣。`weather_forecast` 只把經緯度送到 Open-Meteo，依查詢地點的時區回傳當前整點及後續兩個整點的逐時預報。重載後確認日誌出現 `MCP server 'weather': connected, 1 capabilities registered`，再詢問臺北現在及接下來兩小時的氣溫與降雨機率，核對原 Topic 的來源與時段。停用時備份設定、移除 `tools.mcpServers.weather` 並依本節重載。

實測回覆使用 `Asia/Taipei` 的 23:00、次日 00:00 和 01:00。跨午夜案例納入回歸測試。 [原 Topic 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647169223)

### 從 Zulip 驗收 Brave DevTools

複驗 `WX-BRAVE-B7C` 通過開頁、快照和關頁。Brave 沿用已登入工作階段，測試分頁顯示 WebUI overview。天氣查詢同回合由 Open-Meteo 提供。 [原 Topic 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647169420)

先前 `new_page` 和 `list_pages` 曾各觸發 30 秒逾時。這次複驗確認瀏覽器操作已恢復，逾時根因仍未確認，日後可能再發生。若再次逾時，先以 `list_pages` 檢查 Brave Beta 的偵錯連線。天氣查詢可獨立使用 `weather_forecast`。

1. 檢查當次啟動的 gateway 日誌，確認 `Zulip event queue ready`，且 `brave-devtools` 已連線並註冊五項工具。
2. 由允許的操作者在 `nanobot-test-b` 發送帶唯一測試碼的訊息，請 Bot 用 `new_page` 開啟 `http://localhost:18765/`，用 `take_snapshot` 讀取登入頁標題與欄位，再以 `close_page` 關閉測試分頁。在原 Topic 用純文字回覆畫面內容。
3. 比對同一回合的三項工具紀錄及原 Topic 文字回覆。

2026-12-04 測試 `ZB-8F2E` 通過。Bot 讀到 `Connect to nanobot` 和 `WebUI password`，關閉測試分頁並在原 Topic 回覆。Gateway 紀錄確認三項工具均有執行，Zulip 與 WebUI 健康檢查通過。 [驗收回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646161276)

#### 從 Zulip 驗收 PNG 附件

1. 在同一個私有 Topic 發送帶唯一測試碼的訊息，請 Bot 新開 `http://localhost:18765/` 並呼叫 `take_screenshot`。省略 `filePath`，讓 nanobot 接收影像附件。
2. 請 Bot 用 `message` 的 `media` 欄位附回 PNG。省略 `channel` 和 `chat_id`，沿用原 Topic，完成後關閉測試分頁。
3. 在 Brave 確認 Zulip 原 Topic 的圖片可載入，並比對同一回合的截圖與 `message` 工具紀錄。

每次回覆可附一張本實例產生的 PNG，上限為 8 MiB。上傳前與貼出連結前都會重新核對私有頻道成員及原訊息路由。若上傳完成後路由或成員變動，Bot 會停止貼出連結。

2026-12-05 測試 `ZB-PNG-3C81` 通過。Bot 在 `nanobot-test-b` 回傳 2898 × 1908 的原始 PNG，Brave 確認 Zulip 載入 840 × 553 的預覽圖。Gateway 紀錄確認 `take_screenshot`、`message` 和 `close_page` 都有執行。部署後 Zulip 與 WebUI gateway 健康檢查均通過。Ruff 通過，Zulip 與通道註冊回歸為 41 項通過、1 項跳過。 [Zulip 附件回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646915899)

#### 從 Zulip 上傳 PNG 讓 Bot 讀圖

1. 在已綁定的私有 Topic 按 **Upload files**，上傳單張 PNG，輸入想問的問題，等上傳完成再送出。每張圖上限 8 MiB、1600 萬像素。
2. 用一張內容可辨識、檔名和問題都未透露答案的合成圖驗收。確認 Bot 在原 Topic 回覆圖片內容。

Bot 先核對操作者、原訊息及頻道成員，從同一 Zulip 站台以短效連結下載。驗證後的影像存在實例的媒體目錄，並作為圖片輸入交給 Magpie 模型。下載或格式檢查失敗時，Bot 在原 Topic 回報。

2026-12-05 測試 `ZB-IN-A741` 通過。Bot 正確辨識 3 個藍色圓形和 1 個紅色正方形。Ruff 通過，Zulip 與通道註冊回歸為 46 項通過、1 項跳過。 [Zulip 讀圖回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646918374)

#### 快照 `9b5c6ec` 雙向 PNG 複驗

2026-12-05，常駐 gateway 通過唯讀 preflight。Zulip API 確認兩個 Topic 各收到一則原路回覆，SQLite 確認兩個獨立 Session。WebUI 與 Zulip gateway 的健康檢查均通過。

| Topic | 請求 ID | 驗收結果 |
|---|---|---|
| `nanobot-test-a` | `646921410` | Bot 正確辨識上傳圖中的 2 個綠色三角形與 4 個紫色圓形。 [讀圖回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-a/near/646921431) |
| `nanobot-test-b` | `646921438` | Bot 用 Brave 擷取 localhost 登入頁，透過 `message.media` 附回 PNG，Zulip 載入 840 × 553 的預覽圖。 [截圖回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646921469) |

#### 快照 `9b5c6ec` 重啟後的 Session 接續

2026-12-05，在兩個私有 Topic 各寫入不同的合成測試碼，再重啟 `local.nanobot.zulip`。確認新 PID 與 Cloud 事件佇列就緒後，分別送出未包含測試碼的回想訊息。Zulip API 確認兩邊都正確取回各自的測試碼，並各在原 Topic 回覆一次。SQLite 確認兩個 Session 的 key 和 generation 與重啟前一致，且各自的 revision 在回想後增加。兩個 gateway 的健康檢查均通過。

| Topic | 重啟前請求與回覆 ID | 重啟後請求 ID | 重啟後回覆 |
|---|---|---|---|
| `nanobot-test-a` | `646922956`、`646922962` | `646923068` | [646923075](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-a/near/646923075) |
| `nanobot-test-b` | `646922960`、`646922969` | `646923065` | [646923073](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646923073) |

#### 快照 `9b5c6ec` 輪詢中斷與佇列恢復

2026-12-05，暫停常駐 poller，以獨立 home 和 workspace 執行 Cloud 驗收。只在測試程序注入一次輪詢讀取錯誤。nanobot 重試後沿用原佇列，並在原 Topic 回覆。接著由測試程序撤銷自己註冊的佇列，Zulip Cloud 回傳 `BAD_EVENT_QUEUE_ID`，nanobot 自動註冊新佇列。

| 驗收情境 | Topic | 請求 ID | 回覆與結果 |
|---|---|---|---|
| 輪詢重試 | `nanobot-test-a` | `646925186` | [646925201](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-a/near/646925201)，沿用原佇列回覆一次。 |
| 重建佇列後讀圖 | `nanobot-test-a` | `646925260` | [646925287](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-a/near/646925287)，辨識 3 個橘色正方形與 1 個綠色圓形。 |
| 重建佇列後回傳 PNG | `nanobot-test-b` | `646925267` | [646925316](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646925316)，Brave 載入 840 × 553 的圖片預覽。 |

收工後停止隔離程序、清除臨時設定，並確認常駐 Zulip 重新註冊佇列，以及 WebUI 與 Zulip gateway 健康檢查通過。本輪涵蓋單次輪詢中斷及 Cloud 佇列撤銷後的新訊息。整台 Mac 離線與失效期間的漏訊補送仍未實測。

#### 快照 `9b5c6ec` 附件上限與失敗處理

2026-12-05，透過 Brave 在 `nanobot-test-b` 上傳兩張有效的合成 PNG，並以 Zulip API 核對原 Topic 的 Bot 回覆。

| 檔案大小 | 請求 ID | Cloud 驗收結果 |
|---|---|---|
| 8 MiB（8,388,608 bytes） | `646925995` | 模型正確辨識 3 個深藍色圓形和 1 個紅色正方形。 [讀圖回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646926010) |
| 8 MiB 加 1 byte | `646925998` | nanobot 在收圖階段拒絕檔案，Bot 在原 Topic 提示 8 MiB 上限。 [超限回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/646926007) |

隔離 HTTP 測試涵蓋出站邊界與四種故障。恰好 8 MiB 會送出上傳與發訊請求，超限檔案在上傳前被拒。模擬上傳逾時或回傳 HTTP `413` 時，Bot 不會貼出附件連結。模擬上傳成功後發訊回傳 HTTP `503`，或發訊成功但確認回應遺失時，Bot 記錄結果未確認，兩種情況都沒有重送。出站故障使用模擬 HTTP 回應。

同一快照重跑 `nanobot/channels/zulip/tests` 為 28 項通過、1 項跳過。加上 `tests/channels/test_channel_setup.py` 後為 46 項通過、1 項跳過。WebUI 和 Zulip gateway 的健康檢查均通過。

## 快照 `5b8c57ff` 更新後複驗

2026-12-05 以 `gh api` 固定 SHA tarball 從 `9b5c6ec04` 更新至 `5b8c57fff6c2be045d2139652ab1c5df9b104fa7`（v0.4.2）。候選版通過 WebUI 建置、Ruff 和 Zulip 唯讀 preflight。Zulip、WebSocket、通道設定、命令與觸發器回歸共 848 項通過、1 項跳過。切換後重跑 Zulip 測試為 39 項通過、1 項跳過。更新後兩個 gateway 健康檢查通過，Zulip 註冊新事件佇列，localhost 提供新建置的 WebUI 資源。公開 Cloudflare Access 入口驗證未登入時回傳 HTTP `302`。 [上游提交](https://github.com/HKUDS/nanobot/commit/5b8c57fff6c2be045d2139652ab1c5df9b104fa7)

| 驗收項目 | 結果 |
|---|---|
| Session 接續 | 切換前在兩個 Topic 各寫入一個合成測試碼。切換後各自取回原碼，SQLite 確認兩個 Session 的 key 與 generation 延續，revision 均增加。 [A 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-a/near/647367917) · [B 回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647367956) |
| 派工 | `nanobot-test-b` 的五個後端各回傳正確測試碼與派工回執。 [Devin](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647368011) · [OMP](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647368035) · [Codex](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647368060) · [Claude personal](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647368071) · [KiroCrew](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647368082) |
| 天氣 | B Topic 透過 `weather_forecast` 回報臺北時間 `23:00`、次日 `00:00` 和 `01:00`，並標明 Open-Meteo 資料來源。 [天氣回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647367956) |
| 雙向 PNG | A Topic 正確辨識 4 個橘色正方形和 3 個藍色圓形。B Topic 收到 Brave 擷取的空白測試頁 PNG，透過同一 Brave 工作階段下載取得 HTTP `200`，PNG 簽章相符。 [讀圖回覆](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-a/near/647368254) · [截圖附件](https://example.zulipchat.com/#narrow/channel/661629-nanobot-test/topic/nanobot-test-b/near/647368292) |

Brave 的 `new_page` 再次逾時 30 秒。Bot 透過 `list_pages` 找到已建立的空白測試分頁，再完成快照、截圖、附件回傳及關頁。逾時根因仍未確認。

在 OMP 內執行 `/bin/bash sync-upstream.sh`，讓腳本使用 macOS 原生 `mv -fh` 切換 `current`。第一次用 OMP shell 執行時，`mv` 不支援 `-h`，所以腳本雖印出候選 SHA，`current` 仍指向舊版。切換後以 `readlink current` 核對目標，再檢查兩個 gateway 及當次 Zulip 事件佇列。前一版快照、設定與兩份通過 SQLite `quick_check` 的 Session 備份保留供回退。

## 輪替與排錯

- **輪替 API key**。先確認使用這支 Bot 的實例，並停止其 poller。在 Zulip Bot 管理頁重新產生 API key，再依下載步驟核對並更新受限檔案和隔離設定。舊 key 可能立即失效，所以輪替要安排在操作者核准的時間。以 `users/me` 和唯讀 preflight 驗證新 key，再恢復 poller 並驗證一次原 Topic 回覆。
- **`401` 或 `403`**。檢查站台、Bot 啟用狀態及憑證版本。先做 `users/me`，再確認 Bot 有權讀取該頻道和成員。
- **preflight 拒絕頻道或 Topic**。比對數字 Stream ID、私有與歷史共享設定、訂閱者清單和 Topic 的完整拼法。Bot 多訂閱一個頻道、出現額外成員，或查不到成員時均先暫停。
- **註冊事件佇列回 `400`**。Cloud 曾因選填 `client_capabilities` 缺少 `notification_settings_null` 而拒絕註冊。這個通道只處理有明確名稱的 Topic，使用 `event_types` 與 `apply_markdown` 即可。更新後須重新驗證事件佇列能註冊。
- **收不到事件或沒有回覆**。先確認事件佇列完成註冊，再核對實際發訊息的 User ID、Stream 與 Topic。佇列過期後會重新註冊，不補送中間事件。回覆若逾時且結果不明，先查看原 Topic，避免重送已成功的回覆。
- **Topic 改名或搬移**。整個 Topic 在同一 Stream 改名時，先停 poller，確認要延續舊歷史才保留原 binding ID 並改名稱。重用舊名稱或搬到另一個 Stream 時改用新的 binding ID，再跑 preflight。
- **上游更新**。依[專案規格](../nanobot-spec.md)走 `gh api` 及固定 SHA tarball。先移植本機套件並跑 Zulip 測試。隔離試行前先停常駐 poller，避免同一 Bot 同時註冊兩個佇列。切換 `current` 後重啟 LaunchAgent，再驗證 Cloud 佇列與原 Topic 回覆。 [Zulip 設計與路由契約](plan-r1.md)
