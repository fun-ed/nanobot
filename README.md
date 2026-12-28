# nanobot 本機部署與整合

本專案維護 `HKUDS/nanobot` 在 macOS 上的雙實例部署（WebUI 與隔離 Zulip Cloud），模型統一經由 Magpie 路由，並包含本機 RTK 指令輸出精簡、Cloudflare Access JWT 驗證與升級驗收規範。

## 架構總覽

| 項目 | WebUI (`state/`) | Zulip (`state/zulip/`) |
|---|---|---|
| **Runtime** | `current` → `upstream/4055d92a336d2cb0044447574e981f0ba585a415`（v0.5.1，**Python 3.13.18**） | 共用 `current` snapshot（**Python 3.13.18**） |
| **Port / 啟動** | `18765`（WebUI）/ `18766`（health），background gateway | `18767`（health），LaunchAgent `local.nanobot.zulip` |
| **設定 / Session** | `state/config.json`、`state/sessions/` | `state/zulip/config.json`、`state/zulip/sessions/`（完全隔離） |
| **Skills** | `state/workspace/skills/`（`installed_only=True`） | symlink 共用 `state/workspace/skills/` |
| **MCP** | `agentgateway`（94）、`brave-devtools`（5）、`calc`（0）、`confirm`、`magpie-image`（3）、`magpie-vision`（2）、`serena`（24） | `brave-devtools`（5）、`weather`（唯讀） |
| **Shell / 檔案工具** | 啟用（含 **RTK 自動改寫**） | **停用**（不執行 `rtk` 或本機命令） |

## 關鍵設計與目前設定

- **Python 版本鎖定 3.13.18（禁止預設用 3.14／3.15）**
  - 2026-12-25 實測 `mise` 的 Python 3.15.3 與 3.14.10 皆預設開啟 `sys._jit` 並編入 `--with-tail-call-interp`，3.15.3 已在 `asyncio` 串流時觸發 `'Timeout' object has no attribute 'send'`、`Task got bad yield` 與 `SIGSEGV` crash（見 [2026-12-25 紀錄](docs/2026-12-25-compaction-timeout-and-rtk.md)）。
  - nanobot 屬 LLM／HTTP／MCP I/O 密集服務，3.13.18 在體感速度上幾乎無差異；候選快照 `.venv` 必須以 Python 3.13 建立，並由 `sync-upstream.sh --activate` 自動檢查版本與 `nanobot` import 來源。
- **模型備援鏈與 compaction 門檻**
  - 預設模型：`devin/swe-2-1`（preset `magpie`）；`fallbackModels`：`["gpt-6.2-sol", "gpt-6.1-terra", "magpie-glm-flash"]`。
  - 移除重複主模型與低上限 `gpt-6-luna`（144k，仍保留可手動選用），將 **fallback 鏈**最小有效輸入上限維持在 **372,000 tokens**（含主模型 `devin/swe-2-1` 時仍受其 `262,144 - 65,536 = 196,608` 窗口限制）。
- **RTK 自動改寫（WebUI）**
  - `current/nanobot/agent/tools/shell.py` 在安全 guard 檢查通過後呼叫 `rtk rewrite` 自動壓縮指令輸出（可用 `NANOBOT_RTK_REWRITE=0` 停用；`rtk bypass <cmd>` 保留原樣）。
  - `sync-workspace-agents.sh` 同步 WebUI 與 Zulip 的 `AGENTS.md`，維持兩端指引與隔離邊界一致。
- **Magpie 圖片功能（WebUI）**
  - `magpie-image`（3 capabilities）與 `magpie-vision`（2 capabilities）已於 WebUI 啟用並連線驗證。

## 常用操作

```bash
# 檢查 WebUI 與 Zulip AGENTS.md 是否與產生器一致
./sync-workspace-agents.sh --check

# 健康檢查
curl -sS http://127.0.0.1:18766/health
curl -sS http://127.0.0.1:18767/health

# 重啟 WebUI gateway
current/.venv/bin/nanobot --home "$PWD/state" gateway restart

# 重啟 Zulip LaunchAgent
launchctl kickstart -k "gui/$(id -u)/local.nanobot.zulip"
```

## 升級與文件對齊規則

每次升級（`sync-upstream.sh` / `nanobot-upgrade` skill）完成驗收後，須同步檢查並更新：
1. `README.md`、`AGENTS.md`、`docs/nanobot-spec.md` 與相關 `docs/` 紀錄，確保與實際 SHA、Python 版本、`fallbackModels`、RTK/local patch、MCP 狀態一致。
2. 確認本機 patch（`shell.py` RTK 自動改寫、`openai_compat_provider.py` traceback log）已移植或由上游涵蓋。
3. 從乾淨暫存目錄去敏（保留 `.gitignore`，不含 `.env*`、`state/`、`backups/`、`.venv/`、金鑰與個人識別資訊）後，commit／push 至 [`fun-ed/nanobot`](https://github.com/fun-ed/nanobot)。

## 文件索引

- [專案規格與架構](docs/nanobot-spec.md)
- [專案規則](AGENTS.md)
- [術語表](GLOSSARY.md)
- [Zulip Cloud SOP](docs/2026-12-04-zulip-channel/cloud-sop.md)
- [2026-12-25 CPython 3.15 JIT crash、compaction 與 RTK 紀錄](docs/2026-12-25-compaction-timeout-and-rtk.md)
- 去敏設定範本：`config.example.json`、`zulip-config.example.json`（僅存於乾淨發行包／repo）
