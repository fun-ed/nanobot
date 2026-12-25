---
schema: project-session-note-v1
project: nanobot
jira: N/A
wiki: N/A
repository: HKUDS/nanobot
folder: docs
occurred_start: "2026-12-25T14:46:17+08:00"
occurred_end: "2026-12-25T17:12:58+08:00"
device: local-mac
harness: other
cli: agy
model: Gemini Helium (Medium)
effort: medium
session_name: nanobot compaction timeout fix and rtk sync
---

# 2026-12-25 問題排查與修正紀錄

## 1. WebUI 出現 `Failed to compact a long context`

### 現象
- 使用 `ollama-cloud/deepseek-v4.1-flash:1214` 查詢信用卡權益並連續執行多次 `web_fetch` / `web_search` 後，WebUI 顯示紅字 `Failed to compact a long context`（對應 `context_pressure.failed`）。
- 該回合在 `2026-12-25 14:47:14` 至 `14:48:18` 耗時約 121 秒後以錯誤結束。

### 根因（兩個問題疊加）
1. **實際失敗原因（非 context window）**：
   - `state/logs/gateway.log` 紀錄所有重試與 fallback（含 `deepseek-v4.1-flash:1214`、`codex/gpt-6.2-sol`、`codex/gpt-6.1-terra`、`codex/gpt-6-luna` 與 compaction 的 `source='dream'`）都在 0.7s–6.6s 內拋出 Python 例外：`Error calling LLM: 'Timeout' object has no attribute 'send'`。
   - Magpie 紀錄對應時間點回傳 HTTP `499: the agent canceled the request`（`14:47:14`、`14:47:36`、`14:47:57`、`14:48:10`，以及 `15:00:42`），證實是 nanobot Python 端自行中斷，非 Magpie 或上游 LLM 回 5xx。
   - `OpenAICompatProvider._handle_error` 原本只回傳字串訊息，未記錄非 SDK 例外的 traceback，導致當下無法直接看出觸發行號。
   - 以相同 venv（Python 3.15.2、`openai-3.76.1`、`httpx-0.28.1`、`httpx2-2.18.2`）單獨重測該 session 訊息、`tools`、`max_tokens=384000` 及 `codex/gpt-6.2-sol` 皆成功，表示例外依賴 live gateway 的特定狀態或路徑。
2. **過早觸發 compaction 與重複重試（context window 相關）**：
   - `state/config.json` 的 `fallbackModels` 原為 `["deepseek-v4.1-flash-1214", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"]`。
   - `deepseek-v4.1-flash-1214` 同時是 session 主模型與第一個 fallback，導致失敗時連打兩輪（4 + 4 = 8 次）。
   - `gpt-6-luna` 有效輸入上限僅 `272,000 - 128,000 = 144,000` tokens；因 fallback chain 取整條鏈最小值，連帶將 1M context 模型的 compaction 門檻拉低至約 144k。

### 解決方案與驗證
1. **補上 traceback 紀錄**：在 `current/nanobot/providers/openai_compat_provider.py` 的 `_handle_error` 中，遇到無 HTTP body 的 `AttributeError` / `TypeError` 時以 `logger.opt(exception=e).warning(...)` 記錄完整 stack trace（不改變原有回傳與重試行為）。
   - 注意：此修改位於上游快照 `upstream/68951c79901d6a3a3f71b02d15de1b5a7e7aedb9/`，下次執行 `sync-upstream.sh` 切換快照時需重新移植或確認是否已由上游修復。
2. **調整 `fallbackModels`**：備份原設定至 `state/config.json.bak-20261225-timeout-fix`，將 `fallbackModels` 改為 `["gpt-6.2-sol", "gpt-6.1-terra", "magpie-glm-flash"]`（移除重複的 `deepseek-v4.1-flash-1214` 與低上限的 `gpt-6-luna`；各 preset 本身仍保留可手動選用），最小有效輸入上限由 **144,000 提升至 372,000**。
3. **驗證**：通過 `py_compile` 與 `json.tool` 檢查後執行 `nanobot gateway restart`（新 PID `19435`），確認 `http://127.0.0.1:18766/health` 回傳 `HTTP 200`（`ready: true`, `websocket: "running"`）且 log 顯示 `Agent loop started`。
4. **未執行**：此工作目錄不是 git repository（無 `.git`），無法執行 `commit` / `push`。

## 2. 將 RTK 說明整合至 nanobot WebUI 與 Zulip

### 現況與限制
- `rtk 1.4.0` 已安裝並位於 WebUI `tools.exec.pathAppend` 中。
- `rtk init --agent` 目前不支援 nanobot hook，且 `magpie` CLI 無獨立 `rtk` 子命令。
- Zulip 實例依隔離規範停用 shell/`exec`。

### 解決方案與驗證
- 更新 `sync-workspace-agents.sh`，為 WebUI `AGENTS.md` 新增 RTK 使用指引（優先使用 `rtk ls` / `find` / `rg` / `grep` / `git` / `diff` / `log` / `test`，異常時才用 `rtk bypass <cmd>`），並為 Zulip `AGENTS.md` 新增權限邊界說明（停用 shell/`exec`，不執行 `rtk`）。
- 執行 `./sync-workspace-agents.sh && ./sync-workspace-agents.sh --check`，兩份 `AGENTS.md` 已更新且驗證通過，備份位於 `backups/instructions-sync/20261225-171238/`。

## 3. 根因確認與徹底修復：CPython 3.15.3 JIT SIGSEGV

### 確認證據
- `17:10:29`：`codex/gpt-6.2-sol` 失敗訊息為 `Error calling LLM: Task got bad yield: <async_generator_wrapped_value object at 0x11182d9f0>`。
- `17:14:48`：PID `19435` 直接 **SIGSEGV**（`KERN_INVALID_ADDRESS at 0x0`），macOS crash report `~/Library/Logs/DiagnosticReports/python3.15-2026-12-25-171448.ips` 指向：
  - `_TAIL_CALL_SEND` → `_PyEval_EvalFrameDefault` → `gen_send_ex` → `task_step_impl`
  - `_TAIL_CALL_ENTER_EXECUTOR`（CPython 3.15 JIT executor）
- `current/.venv/bin/python`（原本的 3.15.3）確認 `sys._jit.is_enabled() == True` 且含 `TAIL_CALL` interpreter。
- 結論：今天三個現象（`'Timeout' object has no attribute 'send'`、`Task got bad yield: <async_generator_wrapped_value>`、gateway SIGSEGV crash）皆為同一個 **CPython 3.15.3 實驗性 JIT／tail-call interpreter bug**，非 `gpt-6.2-sol` 或 context window 本身問題。

### 徹底修復與驗證
- 備份舊環境至 `current/.venv.bak-py315`。
- 以 `uv` + **CPython 3.13.18**（`jit: None`）重建 `current/.venv`，安裝原本 150 個套件（含 editable `nanobot-ai`），修正 `bin/` shebang（40 個腳本）。
- 重啟 WebUI gateway（PID `66013`，`18766/health` 回傳 `ok` / `ready: true` / `websocket: running`）與 Zulip LaunchAgent `local.nanobot.zulip`（`18767/health` 回傳 `ok` / `ready: true`）。
- 提醒：日後執行 `sync-upstream.sh` 重建候選 snapshots 時，確認使用 Python 3.13（勿用 3.15）。

### 為何不採用 `PYTHON_JIT=0` 留在 3.15
1. `nanobot gateway --background` 會清掉外層環境變數，每次啟動、LaunchAgent、上游同步都得維護 wrapper，漏掉就會靜默回到 JIT 開啟狀態。
2. mise 的 Python 3.15.3 build 同時帶有 `TAIL_CALL` interpreter（crash 堆疊頂端為 `_TAIL_CALL_SEND`），設 `PYTHON_JIT=0` 無法保證完全避開。
3. 上游 `pyproject.toml` 基準為 `requires-python = ">=3.11"`（`pythonVersion = "3.11"`），留在 3.13.18 長期維護成本最低。

## 待辦與未來開發改進
- **上游同步 Python 版本鎖定**：確保 `sync-upstream.sh` 候選環境固定使用 Python 3.13，避免回到 3.15 JIT。
- **Patch 持久化**：視需要保留或移除 `openai_compat_provider.py` 的 traceback patch（或回報至 upstream `HKUDS/nanobot`）。
- **清理舊環境備份**：穩定運作一段時間後，可移除 `current/.venv.bak-py315`。
- **RTK 自動化**：評估在 nanobot `exec` 工具層實作 PreToolUse / 指令改寫 hook（取代目前僅靠 `AGENTS.md` 提示模型主動呼叫 `rtk`），讓壓縮更穩定。
- **Compaction 門檻策略**：評估讓主模型先依自身 `contextWindowTokens` 運作，僅在實際切換至小視窗 fallback 前才執行 compact，避免 1M 模型被較小備援提前拖累。
- **版本控制**：確認實際 git repository 位置後，將本機調整與文件納入版本控制。
- **記憶同步**：待操作者明確指定既有 Hindsight bank（例如 `domain-llm-ops`）後，依 `Markdown → Cognee → Hindsight` 契約完成同步。
