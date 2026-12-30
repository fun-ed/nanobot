# nanobot 本機部署與整合規格

修訂 r3。這份規格彙整操作者已提出的需求和現有部署決策，供後續更新與驗收使用。彙整稿的獨立審查狀態為 `NOT_REVIEWED`。Zulip 的設計與實作審查見[設計方案](2026-12-04-zulip-channel/plan-r1.md)、[設計審查](2026-12-04-zulip-channel/review.md)及[實作審查](2026-12-04-zulip-channel/implementation-review.md)。術語見 [nanobot 術語](../GLOSSARY.md)。

## 問題與目標

操作者要在自己的 Mac 執行 `HKUDS/nanobot`。更新時要保留本機整合，聊天逾時後要能接著處理原回合，並能從 localhost、Cloudflare Access 和 Zulip Cloud 進入同一套 nanobot。Zulip 試行使用獨立 gateway 與資料，避免把既有聊天或工具權限帶進測試。

## 操作者需求

1. 首次安裝與後續更新都用 `gh api` 取得上游 SHA 和該版 tarball。禁止 full clone。
2. 模型統一經 Magpie。可在 WebUI 選用 Devin、GLM-5.3-Flash、Luna、Terra 和 Sol，模型上限依 Magpie 目錄設定。
3. 主模型串流逾時時，重試用完即可在原回合切到備援，延用已取得的工具結果和對話。
4. 公開入口比照 KiroCrew，只需 Cloudflare Access。localhost 保留 nanobot 的 WebUI 密碼。兩種入口都應能使用 REST 和 WebSocket。
5. 共享 skills 採選用清單。包含 `agwctl`、`personal-memory`、`deslop` 和 `unslop`。接入 Magpie 外掛與 `agentgateway`，`kubectl-radar` 暫緩。
6. Zulip 參考 KiroCrew 的路由方式，依官方 Channel Package Guide 實作。Stream、Topic 與操作者 User ID 必須按下方契約對應到 Session 和回覆路由。
7. 瀏覽器操作與驗收一律使用 `brave-devtools` MCP 和 Brave Beta。瀏覽器未開啟時自動啟動，依[專案測試規則](../AGENTS.md)連線。
8. nanobot 先整理帳單、Email、報告、研究資料、架構方案與會議紀錄。工程任務帶著原對話、指定 repo、執行者、授權範圍和驗收條件派出，完成或失敗都回報原對話。個人專案可位於 `~/temp`。工作專案須確認實際路徑及資料授權，`~/trendmicro_code` 和 `~/trendmicro-code` 是不同目錄。
9. 對照 nanobot 與 OMP 的技能及 MCP，以已啟用技能、可呼叫工具與登入狀態為準。nanobot 沿用 `~/.agents` 的選用清單。新增技能或 MCP 前要確認其依賴、權限與適用入口。

## 架構與責任

| 部分 | 資料來源與責任 |
|---|---|
| 上游版本 | GitHub `HKUDS/nanobot` 的 `main` 和固定 SHA tarball。`sync-upstream.sh` 管理按 SHA 保存的快照及 `current` 指標。切換前要移植並驗證本機 Zulip 套件與 Access JWT 驗證。保留前一版快照和設定備份供回復。 |
| 本機與公開登入 | 本機 WebUI 只綁 loopback。公開入口 `nanobot.example.com` 經 nanobot 專用 Tunnel，沿用 KiroCrew 的 owner-only Access 政策，應用工作階段 24 小時。Tunnel 驗證專屬應用 JWT。nanobot 端也驗證簽章、期限、簽發者與 Audience，並限制來源代理與公開 Host。本機仍由 nanobot 驗證密碼。回復時還原 gateway 和 Tunnel 的備份設定。 |
| skills、MCP 與外掛 | 選定的 `~/.agents/skills` 或 personal skills 接到 nanobot 的 workspace。WebUI 的 MCP 包含 `agentgateway`、`brave-devtools`（5）、`calc`、`confirm`（1）、`magpie-image`（3）、`magpie-vision`（2）與 `serena`（24）。Brave 使用既有 Beta 工作階段，工具限於預覽分頁、快照及截圖。Magpie 安裝 `@magpie-community/agent-nanobot`。外掛和 gateway 是否共用設定須讀回確認。 |
| Zulip | Zulip Cloud 提供 Bot、私有頻道成員、事件和訊息身分。nanobot 的原生 Zulip 套件管理驗證、事件輪詢、Session 和回覆。`local.nanobot.zulip` LaunchAgent 使用獨立 home 與 workspace，沿用已驗收的私有頻道和兩個 Topic。回復時卸載 LaunchAgent 並保留訊息和 Session。 |

### 上游快照移植檢查

- **Python 版本鎖定 3.13（禁止預設用 3.15）**：建立候選 `.venv` 時明確指定 Python 3.13（例如 `uv venv --python <python-3.13-path>`），切換前確認 `.venv/bin/python` 版本為 3.13 且 `getattr(sys, '_jit', None)` 為 `None`。2026-12-25 已實測 Python 3.15.3 預設開啟 JIT／tail-call interpreter 會在 `asyncio` 串流時觸發 `'Timeout' object has no attribute 'send'`、`Task got bad yield` 與 `SIGSEGV` crash（詳見 [2026-12-25 紀錄](2026-12-25-compaction-timeout-and-rtk.md)）。
- **移植檢查與驗證**：
  - 移植 Zulip 派工與天氣時，核對 `nanobot/channels/zulip/` 下的 `dispatch.py`、`runtime.py`、`config.py`、`kirocrew_lab.py`、`weather_mcp.py` 及 `tests/`。確認候選版讀取各派工的 `*TopicBinding`，包含 `kirocrewTopicBinding`，以及 `tools.mcpServers.weather` 指向候選版的工具。
  - 核對 `state/config.json` 的 `fallbackModels`：避免與常用主模型重複，也避免混入低上限模型（如 `gpt-6-luna`）拉低整條鏈的 compaction 門檻。
  - 切換前在候選快照執行 `mise exec -- .venv/bin/pytest -q -o addopts='' nanobot/channels/zulip/tests nanobot/channels/websocket/tests/test_cloudflare_access.py`，並執行 `./sync-workspace-agents.sh --check` 確認 WebUI 與 Zulip 的 `AGENTS.md`（含 RTK 指引）一致。
  - **本機 patch 移植檢查**：確認 `nanobot/agent/tools/shell.py` 的 RTK 自動改寫（`_maybe_rewrite_with_rtk`，支援 `NANOBOT_RTK_REWRITE=0`）與 `nanobot/providers/openai_compat_provider.py` 的 `_handle_error` traceback 紀錄是否已移植或由上游涵蓋。
  - 切換後重啟 WebUI gateway（`18766/health`）與 Zulip LaunchAgent（`18767/health`），依 [Zulip 派工 SOP](2026-12-04-zulip-channel/cloud-sop.md#從-zulip-派工) 重跑已啟用後端的合成題，再依 [天氣 SOP](2026-12-04-zulip-channel/cloud-sop.md#從-zulip-查即時天氣) 核對原 Topic 的時段與來源。
  - **文件對齊與同步至個人 repo**：每次升級驗收通過後，同步核對並更新 `README.md`、`AGENTS.md`、`docs/nanobot-spec.md` 與相關 `docs/`（對齊實際 SHA、Python 版本、`fallbackModels`、RTK/patch 與 MCP 狀態），再從乾淨暫存目錄去敏並 commit／push 至 public repo `https://github.com/fun-ed/nanobot`（`main` 分支）。

### Workspace 技能與 ACP 派送

新增技能以目錄連結接入 `state/workspace/skills/`，保留各技能的腳本與資源。nanobot 的明確呼叫語法為 `$技能名稱`，例如 `$acpx-dispatch`、`$atlassian-cli`、`$notion-cli`、`$improve`。教學、規格與文件作業也可呼叫 `$teach`、`$to-spec`、`$docx`、`$pdf`、`$xlsx`。OpenViking 使用 `personal-openviking`，記憶作業沿用 `personal-memory`。`cognee-sync` 可讀取同步政策，整個 session 的自動擷取維持停用。

ACP 使用技能目錄內的 `acpx-dispatch` launcher。文字測試用 `persona-text` 與 `fresh`，工作目錄用當次 workspace。`tools.exec.pathAppend` 加入本機 CLI 目錄，讓 nanobot 的 exec 能找到 `mise`、ACP 及整合工具。程式碼審查或實作須符合 dispatcher 的 worktree 與權限要求。瀏覽器相關技能可載入，nanobot 專案的瀏覽器驗收依根目錄規則使用 Brave DevTools。技能啟用不等於每個外部服務均已完成登入或得到寫入授權。

上游快照 `5ff8b02d` 起，對話可自動探索專案及使用者的 `.agents/skills`。本機移植時在對話的 `ContextBuilder` 使用 `installed_only=True`，以維持操作者選定的 workspace 技能範圍。後續更新須確認未選用的共享技能不會自動載入。

### 模型路由與上限

預設主模型為 `devin/swe-2-1`（preset `magpie`），目前 `state/config.json` 的 `fallbackModels` 順序為 `gpt-6.2-sol`、`gpt-6.1-terra`、`magpie-glm-flash`（已移除重複主模型與低上限 `gpt-6-luna`，`gpt-6-luna` preset 仍保留可手動選用）。`standard` 模式下，串流逾時會先重試主模型最多三次，再在同一回合交給備援。90 秒是已查證版本的預設串流閒置門檻。Devin、GLM 與 DeepSeek 使用 Chat Completions；GPT preset 使用 Responses。

2026-12-30 重新讀取 Magpie `/v1/models`，共 32 款模型。WebUI 啟用 29 款不同文字模型，保留舊 DeepSeek preset 名稱以延續既有 Session（指向 `:1214`），共 30 個 presets。依操作者要求，Sonnet、Opus 使用 Claude 原生 5.6，移除 AGY Claude 5.5 presets。Gemini 3.1 Flash Image 為圖片生成模型。Kimi 的目錄輸出上限等於 context window，nanobot 設為 524,288，以保留 524,288 tokens 的輸入空間。以下為實際目錄與設定值。

| 模型 ID | Context window | Magpie 最大輸出 | nanobot 最大輸出 | API | 目錄圖片輸入 | 實測工具呼叫 | 實測圖片輸入 |
|---|---:|---:|---:|---|---|---|---|
| `ollama-cloud/minimax-m3.1-flash` | 1,000,000 | 524,288 | 524,288 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/beam` | 1,048,576 | 131,072 | 131,072 | Chat Completions | 否 | 通過 | 通過（OCR 複驗） |
| `ollama-cloud/inkling-2-small` | 1,048,576 | 262,144 | 262,144 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/mistral-large-4` | 1,048,576 | 262,144 | 262,144 | Chat Completions | 是 | 通過（複驗） | 通過 |
| `ollama-cloud/ergo` | 1,048,576 | 131,072 | 131,072 | Chat Completions | 否 | 通過 | 通過（OCR 複驗） |
| `ollama-cloud/kimi-k3.1-pro` | 1,048,576 | 1,048,576 | 524,288 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/mimo-v2.6-pro` | 1,048,576 | 131,072 | 131,072 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/deepseek-v4.1-flash:1214` | 1,048,576 | 384,000 | 384,000 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/hy4` | 983,040 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/mimo-v2.6-flash` | 1,048,576 | 131,072 | 131,072 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/glm-5.4` | 1,048,576 | 131,072 | 131,072 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/glm-5.3-flash` | 1,000,000 | 131,072 | 131,072 | Chat Completions | 是 | 通過 | 通過 |
| `ollama-cloud/deepseek-v4-pro:0813` | 1,048,576 | 65,536 | 65,536 | Chat Completions | 否 | 通過 | 通過（OCR 複驗） |
| `claude/claude-opus-5-6` | 1,000,000 | 128,000 | 128,000 | Chat Completions | 是 | 通過 | 通過 |
| `claude/claude-sonnet-5-6` | 1,000,000 | 128,000 | 128,000 | Chat Completions | 是 | 通過 | 通過 |
| `claude/claude-fable-5-2` | 1,000,000 | 128,000 | 128,000 | Chat Completions | 是 | 通過 | 通過 |
| `claude/claude-haiku-5-5` | 1,000,000 | 128,000 | 128,000 | Chat Completions | 是 | 通過 | 通過 |
| `codex/gpt-6.2-sol` | 500,000 | 128,000 | 128,000 | Responses | 是 | 通過 | 通過 |
| `codex/gpt-6.3-astra` | 272,000 | 128,000 | 128,000 | Responses | 是 | 通過 | 通過 |
| `codex/gpt-6.1-terra` | 500,000 | 128,000 | 128,000 | Responses | 是 | 通過 | 通過 |
| `codex/gpt-6-luna` | 272,000 | 128,000 | 128,000 | Responses | 是 | 通過 | 通過 |
| `devin/swe-2-1` | 262,144 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `devin/swe-2-flash` | 262,144 | 131,072 | 131,072 | Chat Completions | 否 | 通過 | 通過（OCR 複驗） |
| `agy-tui/gemini-4-neon` | 1,048,576 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `agy-tui/gemini-4-carbon` | 1,048,576 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `agy-tui/gemini-helium` | 1,048,576 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `agy-tui/gemini-4-hydrogen` | 1,048,576 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `agy-tui/gemini-pro-orchestrator-neon` | 1,048,576 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `agy-tui/gemini-pro-orchestrator` | 1,048,576 | 65,536 | 65,536 | Chat Completions | 是 | 通過 | 通過 |
| `agy-tui/claude-opus-5-5` | 1,000,000 | 65,536 | 未啟用 | Chat Completions | 是 | 未納入 | 未納入 |
| `agy-tui/claude-sonnet-5-5` | 1,000,000 | 65,536 | 未啟用 | Chat Completions | 是 | 未納入 | 未納入 |
| `agy-tui/gemini-3.1-flash-image` | 131,072 | 32,768 | 圖片生成專用 | Chat Completions | 是 | 未納入 | 未納入 |

全量文字驗收透過 nanobot 實際 provider 發送各 preset 專屬合成碼，隔離測試停用 fallback。30/30 正確回覆，Magpie 路由紀錄均確認最後一個實際呼叫為指定 Model ID 且 HTTP 200；WebUI `/api/settings` 讀回 30 個 presets（29 個不同 Model ID）。後續以 streaming provider 全量驗收工具與圖片。30/30 presets 工具呼叫及工具結果續接通過（Mistral Large 4 初次收到結果後重複呼叫，複驗成功）；30/30 正確辨識合成 PNG。Beam、Ergo、DeepSeek V4 Pro 0813、SWE-2 Flash 雖在目錄標示純文字，但經 Magpie 路由實測均能讀圖及辨識隨機 OCR 字碼，已將四個 preset 的 `supportsImages` 設為 `true`。WebUI 讀回 30 個圖片能力啟用的 presets。實測涵蓋 Magpie 路徑，未確認上述四款模型的原生圖片處理方式；長 context 尚未逐款複測。

Magpie 目錄未提供 compaction 門檻。nanobot 的 Responses 路徑用 context window 的 90% 和扣除最大輸出後的窗口取較小值，按各 preset 計算，Sol 和 Terra 為 372,000，Luna 為 144,000。調整後的 **`fallbackModels` 鏈本身**最小有效輸入上限為 **372,000**（原含 `gpt-6-luna` 時僅 144,000）；若計入預設主模型 `devin/swe-2-1`（`262,144 - 65,536 = 196,608`），整體上限仍受主模型本身窗口限制。這些是設定及公式的核對結果，實際長對話觸發和原生 compaction 相容性仍待持續觀察。

### Zulip Session 與回覆路由

按照[官方 Channel Package Guide](../current/docs/channel-package-guide.md)維護原生 Zulip 套件，包含 manifest、runtime、測試與 WebUI 設定。初次 Cloud 驗收使用 nanobot 專用 Generic bot、一個關閉歷史共享的私有 Stream 和一位操作者。頻道只含 Bot 與操作者。隔離 gateway 使用合成資料，停用 shell、外部 MCP、共享記憶整併和 tracing。

- Session 依站台、驗證後的 Bot ID、操作者數字 User ID、數字 Stream ID 和穩定 Topic binding ID 區隔。用 Zulip 回傳的確切 Topic 名稱匹配綁定。操作者 User ID 同時是發送者授權依據。
- 回覆依原始訊息的數字 Stream ID 和原 Topic 發送。進模型及回覆前重查私有頻道成員，回覆前再確認原訊息的 Stream、Topic 和發送者。資料無法確認時停止處理。
- 各 Topic 要有自己的歷史，重啟後能接續。Topic 移動或重用名稱時由操作者確認綁定。核准的操作者可以在綁定的 Topic 傳文字或上傳單張 PNG，Bot 也可附回一張由該實例產生的 PNG。

## 驗收與現況

| 驗收項目 | 檢查方式與狀態 |
|---|---|
| 來源更新 | 目前 `current` 為 v0.5.1 快照 `548a1524f401b5c985ba3c6068ed00005927d467`，Python **3.13.18**（mise）。完整回歸 `4750 passed, 101 skipped, 6 warnings`，WebUI 與 Zulip health、localhost REST、公開 Access REST/WSS、雙 Topic、五後端派工、天氣及雙向 PNG 均通過。詳見 [本次升級紀錄](2026-12-30-upgrade.md)。 |
| 模型對話與工具 | Luna、Terra、Sol 各通過兩輪對話、`read_file` 工具呼叫與 PNG 辨識。已比對 Magpie 實際回應模型及 Responses HTTP 200。 |
| 逾時備援 | 隔離 WebUI 注入主模型串流停滯。四次嘗試失敗後，真正的 GLM 經 Magpie 接手同回合，沿用文字檔與圖片工具結果並完成回答。個別 GPT preset 作為主模型時的備援仍待實測。 |
| 兩種登入 | 已驗證公開無 Access 時會轉向登入，既有 Access 工作階段免 WebUI 密碼即可取得 REST 200 與 WSS `ready`。localhost 的正確密碼可使用 REST 和 WS，缺密碼、錯密碼及無效 Access 憑證遭拒。HTTP 路由相關 125 項測試通過。 |
| Zulip 兩個 Topic | 專用 Bot 的唯讀 preflight、Cloud 雙 Topic 收發及重啟後各自接續都已通過。已讀回四組原 Topic 訊息與兩筆 SQLite Session。修正佇列註冊相容性後，通道回歸 439 項通過，另有 opt-in 模型測試先前單獨通過。試行 gateway 已停止。見 [Zulip Cloud SOP](2026-12-04-zulip-channel/cloud-sop.md)。 |

新版 WebUI gateway 的狀態檔從按實例命名的檔案改為 `state/run/gateway.json`。跨這次版本更新時，用舊版 CLI 停止舊程序，切換 `current` 後再用新版 CLI 執行 `gateway --background --port 18766`，並沿用原 home、config 與 workspace。Zulip 仍由 `local.nanobot.zulip` 重啟。

### Cloudflare Access 允許名單

2026-12-05 從 Cloudflare Zero Trust 後台確認，`nanobot.example.com` 只綁定一條 `Allow` 政策 `KiroCrew 5579 owner only`。唯一的 `Include → Emails` 項目為 `owner@example.com`。此政策由 nanobot 與 KiroCrew 5579 共用，修改允許名單會同時影響兩個應用程式。 [nanobot Access 應用程式](https://dash.cloudflare.com/<account-id>/one/access-controls/apps/self-hosted/<app-id>/edit)

重新核對時，在 **Zero Trust → Access controls → Applications → nanobot → Application details → Access policies** 點開該政策，查看 `Include → Emails`，並核對應用程式綁定的全部政策。Cloudflare 對未獲允許的地址也會顯示「A code has been emailed to…」。收到驗證碼並通過驗證後才能登入。 [Cloudflare OTP 說明](https://developers.cloudflare.com/cloudflare-one/integrations/identity-providers/one-time-pin/#log-in-with-otp)

### Cloudflare Access 登入複驗

1. 不帶 Cookie 請求 `https://nanobot.example.com/`。預期回傳 HTTP `302`，且 `Location` 指向 Cloudflare Access 的 `/cdn-cgi/access/login/` 路由。核對目的地時略過 query string。
2. 用 Brave DevTools MCP 在既有 Brave Beta 工作階段開啟公開網址。如果已有有效的 Access 登入，應直接進入 WebUI 的 `#/overview`，畫面不出現 `WebUI password` 欄位。
3. 在同一個已登入的公開分頁核對 `/webui/bootstrap` 與 `/api/sessions` 均回傳 HTTP `200`。沿用 bootstrap 提供的 WebSocket 路徑，在同一公開網域建立 WSS 連線。收到 `ready` 後關閉驗收連線與本次建立的分頁。

2026-12-06 在快照 `5b8c57ff` 通過以上三項。無 Cookie 請求確實導向 Access 登入頁。Brave 沿用既有 Access 工作階段進入 Overview，兩個 REST 端點皆回傳 `200`，WSS 收到 `ready`。

#### 重新登入與一次性驗證碼

1. 用 Brave DevTools MCP 的 `new_page` 指定新的 `isolatedContext` 開啟公開網址。確認顯示 Cloudflare Access 登入頁。
2. 填入允許的電子郵件地址，按 **Send login code**，確認畫面切換到 **Enter your code**。由操作者到信箱收信，再在同一 Brave 分頁直接輸入驗證碼並按 **Verify**。
3. 確認同一分頁直接進入 `#/overview`，並依上節核對兩個 REST 端點與 WSS。關閉本次的隔離分頁。

2026-12-06 在快照 `5b8c57ff` 實測通過。操作者收到並輸入驗證碼後直接進入 Overview，無須再填 WebUI 密碼。`/webui/bootstrap` 與 `/api/sessions` 均回傳 HTTP `200`，WSS 收到 `ready`。隔離分頁已關閉。重送驗證碼與錯誤或過期驗證碼的情境本輪未測。

### Cloudflare Tunnel 出站連線

瀏覽器透過 `443` 連到 Cloudflare Access。Mac 上的 `cloudflared` 透過 `TCP/7844`（HTTP/2）或 `UDP/7844`（QUIC）連到 Cloudflare Tunnel 端點。Tunnel 沒有支援改用 `443` 的設定，切換 `--protocol` 只會改用同一個埠上的另一種傳輸。 [Cloudflare 官方連線規格](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/tunnel-with-firewall/#ports)

2026-12-09 在公司 Wi‑Fi 實測，`region1.v2.argotunnel.com` 和 `region2.v2.argotunnel.com` 各取一個 IPv4 位址，兩個位址的 `TCP/7844` 都逾時，`UDP/7844` 的 QUIC 握手都沒有收到回應。作為對照，Cloudflare 的 `TCP/443` 回傳 HTTP `200`。nanobot 更新前後都觀察到未登入回 `302`，已登入回 `530`，Tunnel 的註冊連線數為 `0`。結果與出站封包被丟棄一致，阻擋位置尚未確認。當次 localhost 和 Zulip 已驗收，公開 REST 和 WSS 待在可連 Tunnel 的網路複驗。

若公司端只需用 `443` 瀏覽，且可遷移 nanobot，可將 nanobot 和 `cloudflared` 一起搬到能連 `7844` 的 VPS 或家用主機，沿用公開網址與 Access。遷移範圍包含兩個實例的設定、Session 資料庫和工作區。若 nanobot 必須留在 Mac，可評估公司核准的 HTTPS 反向中繼，先確認 `443` 的出站長連線及中繼可承載 HTTP 與 WebSocket。兩種方案目前都未部署。

### 本機瀏覽器驗收

先用 Brave DevTools MCP 的 `list_pages` 確認 Brave Beta 連線。操作者指定 `agent-browser` 時，依 [workspace 瀏覽器指引](../state/workspace/AGENTS.md#瀏覽器與本機-webui) 選用獨立視窗或現有 Brave 分頁。

- **Brave CDP 快照**。這台 Mac 的 `127.0.0.1:9222` 正在監聽，但裸埠的 HTTP discovery 回 `404`。改用 Brave 的 `DevToolsActivePort` 提供的完整本機 WebSocket 位址後，`tab list` 找到 `http://localhost:18765/`，以 `tab <tab-id>` 選取該分頁，再執行 `snapshot`。已讀到 `Connect to nanobot` 與 `WebUI password` 欄位。
- **Headed 人工登入**。用 `agent-browser --session <login-session> --headed open http://localhost:18765/` 開啟獨立視窗。操作者在視窗輸入原有 WebUI 密碼並按下 `Connect`。沿用同一 session 讀回快照與 URL，已確認進入 `http://localhost:18765/#/overview`，畫面顯示 `New topic` 和 `Settings`。

#### nanobot 對話內的 Brave DevTools 驗收

1. 在 nanobot WebUI 開新 Topic，用 `$brave-devtools-mcp` 請模型以 `new_page` 開啟 `http://localhost:18765/`，再用 `take_snapshot` 讀取登入畫面。
2. 請模型呼叫 `take_screenshot` 時省略 `filePath`，用 `message` 的 `media` 欄位把 PNG 附回同一個對話，最後用 `close_page` 關閉本次測試分頁。
3. 比對同一回合的 gateway 工具紀錄，並在 WebUI 確認圖片已載入。驗收範圍到 localhost 登入頁為止。

2026-12-04 在工作區限制啟用時通過。頁面快照讀到 `Connect to nanobot` 和 `WebUI password`，gateway 紀錄確認上述 Brave 工具和 `message` 都有執行，WebUI 成功載入 2898 × 1908 的 PNG。 [測試對話](https://nanobot.example.com/#/chat/websocket%3A5f6097ec-0f63-4159-ab67-e533e0e7ac15)

#### nanobot 派工與原對話回報固定驗收

```text
原 WebUI 對話 → nanobot 整理任務 → acpx-dispatch → OMP／Codex／Devin／Claude CLI personal
原 WebUI 對話 ← nanobot 核對並回報 ← dispatcher 回執 ← 執行者

原 nanobot 對話 → nanobot 整理任務 → KiroCrew Dashboard → 指定工作槽位
原 nanobot 對話 ← nanobot 核對並回報 ← sendId 對應的回執 ← KiroCrew
```

OMP 是第一條驗收路徑。Codex、Devin、Claude CLI personal、KiroCrew 和 Zulip 入口各自需要端到端驗收。先用合成資料確認流程，再依授權使用指定 repo。需要讀取 repo 時使用符合派送契約的 `review-repo`，經使用者授權修改時使用 `write`。Claude CLI personal 另需確認操作者選定的帳號。KiroCrew 路徑需要保留 Dashboard 的 `sendId` 與原對話對應。 [KiroCrew 回執驗收](../../kirocrew/kirocrew-private-snapshot/docs/omp-acp/zulip-cloud.md#功能驗收)

1. 用 Brave DevTools MCP 開啟 `http://localhost:18765/`，建立新 Topic，維持工作區限制。送出唯一驗收識別碼及合成會議資料，例如共 86 份，分別完成 29 與 34 份。請子代理寫一句摘要並回傳 `STAGED-<剩餘份數>`。預期值保留在驗收端。
2. 要求 nanobot 在當次 workspace 建立合成 prompt，使用 `$acpx-dispatch` 已安裝的 workspace 入口 `skills/acpx-dispatch/acpx-dispatch`。選 `--agent omp --model magpie/codex/gpt-6.2-sol --profile persona-text --lifecycle fresh --timeout 90 --format json`。`--cwd` 和 `--prompt-file` 使用該 workspace 內的絕對路徑。若工具回報權限阻擋，在原對話回報原因。
3. 比對 nanobot 工具紀錄中的成功狀態、實際模型、ACP session ID 與子代理輸出，再確認原 WebUI Topic 的回覆包含同一份結果。本例預期 `STAGED-23`。保留原對話連結與驗收結果。模型自行計算、只有派工紀錄、回錯 Topic 或缺少 ACP 回執都判定失敗。
4. 若派送失敗，核對原 Topic 是否回報實際錯誤。涉及更新上游、派送工具、模型路由或 WebUI 工作區控制時，依本節重跑成功路徑。只有新增的執行路徑通過同樣條件後，才將它標記為已驗收。

2026-12-05，`OMP-HANDOFF-74C9` 的派送與原對話回報通過。原 Topic 的工具紀錄保存 `ok: true`，OMP Session `01a24508-c7a6-7705-ad58-f5a069092691` 與 WebUI 回覆均核對到 `STAGED-23`。第一次用 launcher 的絕對路徑呼叫時，工作區檢查回報 `path outside working dir`。接著本次已安裝的 workspace 技能入口完成派送。JSON 工具輸出截斷，WebUI 重組的摘要與 OMP 原文有措辭差異。需要逐字交付時，須額外比對完整原文。這次使用 `persona-text` 和合成資料，指定 Git repo 的讀寫仍待驗收。 [本機測試對話](http://localhost:18765/#/chat/websocket%3A06ef19d9-430d-4150-84bc-c3d2511f9c8d)

##### Codex 派工驗收

在新 Topic 用 `Switch directory` 確認工作目錄是 nanobot 預設 workspace，並維持 `Default Permission`。先確認合成 prompt 已寫入，再沿用 ACP 驗收步驟，把參數改成 `--agent codex --model gpt-6.2-sol --profile persona-text --lifecycle fresh --timeout 90 --format json`。將完整 JSON 存到 workspace，串接 `agent_message_chunk` 的文字並核對 Codex Session ID。合成題為 `113 − 27 − 49`，預期 `CODEX-STAGED-37`。

2026-12-05，`CODEX-HANDOFF-51E9` 通過。Codex Session `01a24531-8ded-79d3-883c-1ed1dfc17565` 回傳 `CODEX-STAGED-37`，原 Topic 回報同一結果及派送 session `acpx-dispatch-28203-f48a2a39275a`。前兩次嘗試分別被工作目錄限制與 prompt 缺檔擋下，原 Topic 均有回報。選回預設 workspace 並確認 prompt 存在後，派送正常完成。 [本機測試對話](http://localhost:18765/#/chat/websocket%3Ac200730c-3b99-4366-9c6e-3cf05f20a0b8)

驗收時用 ACP 成功回執確認 `ok: true`，並確認原 Topic 的最終回覆同時包含派送 session 和 Codex 原文。驗收範圍為 `persona-text` 合成文字。指定 Git repo 的讀寫另行驗收。

##### Devin 派工驗收

沿用 Codex 的 workspace、題檔與 JSON 回執檢查方式，將 ACP 參數改為 `--agent devin --model swe-2.1 --profile persona-text --lifecycle fresh --timeout 90 --format json`。`swe-2.1` 解析為 `swe-2-1-medium`。合成題為 `137 − 24 − 48`，預期 `DEVIN-STAGED-65`。

2026-12-05，`DEVIN-HANDOFF-4B72` 通過。ACP 回執為 `ok: true`，Devin Session `fabulous-fowl` 回傳 `DEVIN-STAGED-65`，原 Topic 回報同一結果及派送 session `acpx-dispatch-57911-6dea4f1ecda1`。WebUI 維持 `Default Permission`。本次使用合成文字，Git repo 讀寫另行驗收。 [本機測試對話](http://localhost:18765/#/chat/websocket%3Abb1d0c87-cbcc-452d-bb41-17eb8f58f909)

保留 workspace 內的 `devin-handoff-4b72.json` 作為這次驗收的本機回執。重跑時從 `agent_message_chunk` 取出 Devin 原文，並把同一筆派送 session 和結果與原 Topic 的最終回覆比對。

##### KiroCrew Dashboard 驗收

1. 在受限的 nanobot WebUI Topic 查 `http://localhost:5579/health`。若工具回報 `internal/private URL detected`，確認錯誤出現在原 Topic。需要暫時使用 Full Access 時，先取得該 Topic 的授權，完成後切回 `Default Permission` 並讀回狀態。
2. 由 nanobot 用 5579 的 `active-release` CLI 和既有 Dashboard 登入流程建立 `incognito` 槽位。確認槽位後端為 `omp`，用新的 `sendId` 送出合成任務。若先收到排隊回執，等相同 `sendId` 的回覆，避免重送。
3. 核對 Dashboard 槽位中的 `sendId`、原始回覆與 nanobot 在原 Topic 保存的工具回執及最終回覆。本次合成題為 `94 − 31 − 26`，預期 `KREW-STAGED-37`。

2026-12-05，`KREW-HANDOFF-8D42` 通過。受限模式先在原 Topic 回報阻擋。操作者授權暫時切換後，nanobot 從 KiroCrew 槽位 `chat-657752-1796455187` 取得 `KREW-STAGED-37`，並逐字回報原摘要。已比對 Dashboard API、KiroCrew 對話紀錄及原 WebUI 回覆，再確認 Topic 切回 `Default Permission`。本機舊 CLI 捷徑在登入階段失敗，本次使用與 5579 部署一致的 `active-release` CLI 完成測試。 [本機測試對話](http://localhost:18765/#/chat/websocket%3Aa7968d19-1473-4c84-a362-093fb2bf3878)

##### Claude personal 工作 repo 驗收

Claude 路徑統一使用終端預設的 `claude`，沿用登入 shell 的 Claude personal 工作階段。先用合成提示驗證，再從新的 nanobot WebUI Topic 派送。確認實際 Git repo 和提交後，建立專用 worktree，以 Claude CLI `--restricted` 和唯讀工具執行。現有 `acpx-dispatch` 的 Claude personal 路徑只提供 `write`。預設 `claude` 已通過合成提示，強制指定 profile 目錄會選到另一條登入路徑。 [ACP 派送契約](../../../.agents/docs/acpx-dispatch.md)

1. **Git worktree 盤點**。核對指定 repo 的 worktree 路徑、分支或 detached HEAD、提交和工作樹狀態。以 `git worktree list --porcelain` 核對清單。
2. **產品與 ADE**。從部署程式追到實際使用的 onboarded YAML，核對應用部署 repo 的共用設定、環境資料與區域覆寫。列出產品和環境，明確回答是否含 ADE，附對應欄位或查找範圍。
3. **Agentgateway 跨 EKS 設計**。根據既有設定畫出 cluster／region 的路由、共用組態及 auth 信任邊界。說明身分簽發與 Audience、權限管理、憑證輪替及單一區域故障時的行為。用 repo 證據支撐現況，再提出可驗證的設計。

nanobot 在發起任務的同一 Topic 回報派送狀態、Claude session ID 和本機結果檔。報告須涵蓋三題並附 repo 相對證據位置。驗收範圍為唯讀盤點及設計，內部設定與詳細報告保留在本機。

`CLAUDE-HANDOFF-6E2A` 已通過。從受限 WebUI Topic 啟動預設 `claude`，在兩個專用 worktree 做唯讀查核，並在原 Topic 核對 Claude session ID、完成狀態與本機報告檔名。首次執行時，nanobot 的 exec 環境省略 `USER`，Claude 因此回報未登入。本機重現後，僅在測試程序將 `USER` 設為 `id -un` 的結果，重跑成功。工作區權限維持 `Default Permission`。 [本機測試對話](http://localhost:18765/#/chat/websocket%3Af4f120b8-83c9-415a-8817-fe2a99f3cc2f)

重跑時，在啟動 `claude` 的同一個測試程序先執行 `export USER="$(id -un)"`，再以 `--restricted --strict-mcp-config --tools 'Read,Glob,Grep'` 執行。`tools.exec.allowedEnvKeys` 只能轉交 gateway 已持有的環境變數。若要用它常態轉交 `USER`，先確認 gateway 本身有此值，再從受限 Topic 重跑合成提示。本次驗收採用程序內補值。

報告涵蓋 Git worktree、產品設定與 ADE，以及 agentgateway 跨 EKS 的驗證和區域 Grafana 資料來源設計。部署和資料來源連線留待實測。驗收後先用 `git status --porcelain` 確認專用 worktree 乾淨，保留工作樹外的驗收報告，再從各原 repo 用 `git worktree remove <本次專用 worktree 路徑>` 清理。

## 代理工具選型評估

2026-12-05，依現有 Mac、私有 Zulip、OMP 與 Magpie 的使用情境評估。建議由 nanobot 處理日常問答、讀圖和本機 Brave 操作，由 KiroCrew 處理改 repo、並行工作與需要人工核准的長任務。若只能保留一套，這個環境優先選 KiroCrew，因為工程工作依賴 OMP、工具核准和執行中的任務控制。

| 產品 | 適用情境與取捨 |
|---|---|
| nanobot | 已驗收私有 Zulip、Brave 截圖、PNG 雙向傳輸、佇列恢復和重啟後 Session 接續。Zulip 工具採有限白名單。同步上游時須移植並複驗本機 Zulip 套件與 Cloudflare Access 整合。 [Zulip 驗收](2026-12-04-zulip-channel/cloud-sop.md#快照-9b5c6ec-雙向-png-複驗) |
| KiroCrew | 已驗收原 Topic 工具核准與拒絕、模型和推理等級切換、排隊、停止與排程。工程控制較完整，維護涉及 Gateway、Zulip Bridge、OMP profile 與發行快照。 [KiroCrew Zulip 驗收](../../kirocrew/kirocrew-private-snapshot/docs/omp-acp/zulip-cloud.md#功能驗收) |
| Orca Bots | 本機或自選機器上的多 worktree 工程介面。若比較 KiroCrew 的並行工程操作，優先拿同一個多 worktree 任務試跑。 [Orca Bots](https://orca.dev/bots) |
| OrcaBot | `orcabot.com` 的瀏覽器託管服務提供隔離 Linux VM，適合臨時雲端 coding agent。 [OrcaBot](https://orcabot.com/) |
| Meta Muse | 依本次對「MuseBot」的解讀，指 Meta 的日常雲端助理。適合比較託管生活任務和維護成本。 [Meta Muse](https://muse.ai/) |
| ChatGPT／OpenAI Dots | ChatGPT 適合託管研究、分析和文件交付。Dots 有自己的雲端電腦，適合持續委派任務。 [ChatGPT Work](https://openai.com/chatgpt-work/) · [OpenAI Dots](https://openai.com/index/introducing-dots/) |
| OpenClaw | 自架的對照選項，適合需要更多聊天通道及可換模型或 harness 的情境。 [OpenClaw](https://github.com/openclaw/openclaw) |

nanobot 與 KiroCrew 的判斷以本機部署及驗收紀錄為依據。其餘產品以官方資料為依據，同場實測仍待進行。

### 本機文件與附件

| 入口 | 文件存取與交付 |
|---|---|
| nanobot WebUI | 本機部署啟用檔案工具與工作區限制。已實測 `read_file` 及 PNG。上游文件列出可用 `read_file` 檢視 PDF、DOCX、XLSX、PPTX 等支援格式。這四種格式逐項讀取及編修交付尚未納入本次驗收。 [上游附件契約](../current/docs/configuration.md) |
| nanobot Zulip | 獨立 workspace，停用一般檔案工具與 shell。已驗收單張 PNG 的讀圖與回傳。 [Zulip Cloud SOP](2026-12-04-zulip-channel/cloud-sop.md#從-zulip-上傳-png-讓-bot-讀圖) |
| KiroCrew | 編修本機專案文件可沿用 OMP 的工作區、技能與工具核准流程。Zulip 檔案傳送受工作區或 outbox 路徑、檔案類型及憑證掃描限制。已驗收附件傳輸，Office 文件逐格式編修與交付仍待比較。 [KiroCrew 文件與附件驗收](../../kirocrew/kirocrew-private-snapshot/docs/omp-acp/zulip-cloud.md#功能驗收) |
| Orca Bots | 官方的本機 worktree 適合跟程式碼一起修改 repo 文件。Office 文件流程需再查選用的 CLI 與技能。 [Orca Bots](https://orca.dev/bots) |
| ChatGPT／Dots、Muse 與 OrcaBot | 透過上傳、連接器或雲端執行環境處理獲授權的文件。ChatGPT Work 官方展示報告、分析和簡報交付。你的本機資料夾權限與文件往返仍待同場實測。 [ChatGPT Work](https://openai.com/chatgpt-work/) · [OpenAI Dots](https://openai.com/index/introducing-dots/) · [Meta Muse](https://muse.ai/) · [OrcaBot](https://orcabot.com/) |
| OpenClaw | 自架 Gateway 可以依通道與工具政策提供本機操作。指定資料夾的支援、文件格式與附件交付仍待實測。 [OpenClaw](https://github.com/openclaw/openclaw) |

需要在既有 repo 內修改文件並保留工作紀錄時，優先用 KiroCrew。需要在受限工作區快速讀檔時，用 nanobot WebUI。從手機的私有 Zulip Topic 問圖或取回截圖時，用 nanobot Zulip。

## 範圍與交接

Zulip 使用單一操作者與兩個已綁定的私有 Topic。DM、多操作者及 KiroCrew 歷史匯入留待另行決定。操作者負責 Bot、頻道和上線授權。維護者負責在生效前核對設定、執行驗收並保持可回復版本。規格保留可查核需求、設定鍵和結果，憑證由本機受限檔案管理。
