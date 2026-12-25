#!/usr/bin/env bash
# sync-workspace-agents.sh
# Generate WebUI and Zulip AGENTS.md from ~/.agents/instructions/CLAUDE.md
# plus each instance's local skills, MCP, and workspace rules.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
SHARED_CLAUDE="$HOME/.agents/instructions/CLAUDE.md"
WEBUI_OUT="$ROOT/state/workspace/AGENTS.md"
ZULIP_OUT="$ROOT/state/zulip/workspace/AGENTS.md"
BACKUP_ROOT="$ROOT/backups/instructions-sync"
MODE="apply"

if [[ "${1:-}" == "--check" ]]; then
  MODE="check"
elif [[ $# -gt 0 ]]; then
  echo "Usage: $0 [--check]" >&2
  exit 2
fi

if [[ ! -f "$SHARED_CLAUDE" ]]; then
  echo "ERROR: missing shared instructions: $SHARED_CLAUDE" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

# --- Generate WebUI AGENTS.md ---
{
  cat <<'EOF'
# Workspace Instructions

## 個人 VPS 與 k0s

使用 `ssx`、檢查個人 VPS 或排查 k0s 時，先讀 `$personal-infra-ops` 的 `infrastructure.md`。非互動 shell 需在同一個 Zsh 程序載入 `ssh.zsh` 再執行 `ssx`。用 `mise exec -- kubectl` 或 `mise exec -- helm`，每次明確指定個人 `--kubeconfig`，先核對 context。唯讀驗收用 `$vps-validate`，追查故障用 `$diagnosing-bugs`。變更主機或叢集前先取得核准。

## 瀏覽器與本機 WebUI

所有瀏覽器任務先用 Brave DevTools MCP。Brave Beta 沒開時執行 `open -a '/Applications/Brave Browser Beta.app'`，再用 `list_pages` 確認。依操作者指定改用 `agent-browser` 時，先讀 `agent-browser skills get core`，並使用本次專用、未使用過的 `--session` 名稱。

網頁預覽使用 `$brave-devtools-mcp`。用 `list_pages` 找到目標分頁，再用 `take_snapshot` 讀取畫面結構。需要截圖時，呼叫 `take_screenshot` 並省略 `filePath`，讓 nanobot 接收影像附件。用 `message` 工具的 `media` 欄位交付附件。

- **隔離預覽**。先用 `agent-browser --session <test-session> open http://localhost:18765/`。使用臨時 profile，不帶 `--profile`、`--restore` 或 `--cdp`。
- **人工登入**。需要操作者輸入 WebUI 密碼時，開另一個新工作階段 `agent-browser --session <login-session> --headed open http://localhost:18765/`，請操作者在視窗登入。後續命令沿用同一個 `<login-session>`，等登入完成再繼續。密碼由操作者直接輸入瀏覽器。
- **沿用現有 Brave**。只在操作者指定時使用 CDP。先用 `lsof -nP -iTCP:9222 -sTCP:LISTEN` 確認 `127.0.0.1:9222` 由 Brave Beta 監聽。使用 `agent-browser --session <cdp-session> --cdp 9222 tab list` 確認指定的 localhost 分頁，選到該分頁後再執行 `agent-browser --session <cdp-session> --cdp 9222 snapshot`。保留操作者的其他分頁和瀏覽器流程。

若 `--cdp 9222` 的 HTTP discovery 失敗，讀取 `~/Library/Application Support/BraveSoftware/Brave-Browser-Beta/DevToolsActivePort`。確認第一行是已核對的本機埠、第二行是 `/devtools/browser/` 路徑，再把 `--cdp 9222` 換成 `--cdp "ws://127.0.0.1:$port$ws_path"`。完整 WebSocket 位址只用在本機，不輸出到聊天。找不到指定分頁時，請操作者先在 Brave 開啟 `http://localhost:18765/`。

## Skills、MCP 與 Workspace 使用指引（WebUI）

### nanobot WebUI 與 Zulip 關係與架構

| 項目 | WebUI (`state/`) | Zulip (`state/zulip/`) |
|---|---|---|
| **Runtime** | 共用 `current` snapshot（`upstream/<sha>`） | 共用 `current` snapshot（`upstream/<sha>`） |
| **Gateway / Port** | 獨立程序（`18765` WebUI / `18766` health） | 獨立 LaunchAgent（`18767` health） |
| **Session / 設定** | `state/sessions/`、`state/config.json` | `state/zulip/sessions/`、`state/zulip/config.json`（完全隔離） |
| **Skills** | `state/workspace/skills/`（選用清單） | symlink 指向 `state/workspace/skills/`（共用同一份） |
| **MCP** | `agentgateway`、`brave-devtools`（5 項）、`calc`、`confirm`、`magpie-image`、`magpie-vision`、`serena` | `brave-devtools`（5 項）、`weather`（唯讀） |
| **Shell / 檔案工具** | 啟用 | **停用** |

> 收到「Zulip 為何不能做 X」或跨入口需求時，先確認對應實例的工具與隔離邊界，避免混淆兩個 gateway 的 Session、MCP 與權限。

### Workspace 目錄

- 預設工作目錄：`~/temp/nanobot/state/workspace`（與 Zulip 的 `state/zulip/workspace` 分離）。
- 優先在當前 workspace 內建立暫存檔或派工 prompt，不要隨意寫入 `/tmp` 或跨專案目錄。
- 涉及外部 repo 時，先透過 WebUI 的 `Switch directory` 確認路徑與授權範圍（注意 `~/trendmicro_code` 與 `~/trendmicro-code` 為不同目錄）。

### Skills（選用清單，`installed_only=True`）

- 僅載入 `state/workspace/skills/` 內的技能（與 Zulip 透過 symlink 共用，未列入此目錄的共用技能不會自動載入）。
- 明確呼叫語法為 `$技能名稱`（例如 `$acpx-dispatch`、`$personal-memory`、`$brave-devtools-mcp`、`$vps-validate`、`$diagnosing-bugs`）。
- 派工使用 workspace 內相對路徑 `skills/acpx-dispatch/acpx-dispatch`，維持 `Default Permission`，結果與錯誤一律回報原 Topic。

### MCP 工具（7 項）

- **`agentgateway`**：Agentgateway 工具入口（web search、page fetch、API docs、Hindsight recall、OpenViking）。記憶寫入仍須依 `$personal-memory`（Markdown → Cognee → Hindsight，明確指定既有 bank），不可繞過直接使用 raw retain。
- **`brave-devtools`**（限 5 項：`list_pages`、`new_page`、`take_snapshot`、`take_screenshot`、`close_page`）：沿用 Brave Beta 工作階段；截圖省略 `filePath` 並透過 `message.media` 附回原 Topic，完成後關閉測試分頁。
- **`serena`**（24 項）：目標專案已啟用時，用於 symbol 定義、呼叫端、references 與重構分析；不跨專案誤改。
- **`confirm`**（1 項）：高風險變更或需要操作者核准時呼叫確認。
- **`calc`**：數值與公式計算。
- **`magpie-image` / `magpie-vision`**：圖片生成與影像分析。

### RTK（精簡指令輸出，節省 context window）

- `tools.exec.pathAppend` 已包含 `/Users/edward_oo/.local/bin`（`rtk 1.4.0`）。
- 透過 `exec` 執行常用唯讀／查詢指令時，優先使用 `rtk` 壓縮輸出（例如 `rtk ls`、`rtk find`、`rtk rg` / `rtk grep`、`rtk git`、`rtk diff`、`rtk log`、`rtk test`），降低 context 膨脹與提前觸發 compaction 的機率。
- 若截斷結果需要重跑，依輸出提示處理；僅在結果明顯異常（預期有輸出卻為空、與 exit code 矛盾、或亂碼）時改用 `rtk bypass <cmd>`。
- 本機 nanobot 目前沒有 `rtk` PreToolUse hook（`rtk init --agent` 尚未支援 nanobot），因此由本指引驅動模型主動呼叫 `rtk`。

<!-- shared-instructions:begin · synced from ~/.agents/instructions/CLAUDE.md -->
EOF
  cat "$SHARED_CLAUDE"
  cat <<'EOF'

## Additional Shared References

- `~/.agents/instructions/AGENTS.md`（共用入口與偏好）
- `~/.agents/instructions/SCOPE-CONTROL.md`（實作／修改前必讀）
- `~/.agents/instructions/TASK-RULES.md`（依對應任務區段讀取）
<!-- shared-instructions:end -->
EOF
} > "$TMP_DIR/webui-AGENTS.md"

# --- Generate Zulip AGENTS.md ---
cat > "$TMP_DIR/zulip-AGENTS.md" <<'EOF'
# Zulip Workspace Instructions

## 語言與回覆原則

- 預設使用台灣繁體中文，技術名詞與英文術語保留原文。
- 答案先行、簡潔直接；未執行的動作或無法確認的資訊必須明說。

## Workspace 與隔離邊界

### nanobot WebUI 與 Zulip 關係與架構

| 項目 | WebUI (`state/`) | Zulip (`state/zulip/`) |
|---|---|---|
| **Runtime** | 共用 `current` snapshot | 共用 `current` snapshot |
| **Gateway / Port** | 獨立程序（`18765`/`18766`） | 獨立 LaunchAgent（`18767`） |
| **Session / 設定** | `state/sessions/`、`state/config.json` | `state/zulip/sessions/`、`state/zulip/config.json`（完全隔離） |
| **Skills** | `state/workspace/skills/`（選用清單） | symlink 共用同一份 `skills/` |
| **MCP** | 7 項（含 `agentgateway`、`serena`、`confirm` 等） | 2 項（`brave-devtools`、`weather`） |
| **Shell / 檔案工具** | 啟用 | **停用**（本實例） |

- 本實例工作目錄為 `~/temp/nanobot/state/zulip/workspace`，與 WebUI（`state/workspace`）的 Session 與設定完全隔離。
- 本實例**已停用** shell、WebUI、一般檔案讀寫工具、個人記憶整併與外部未授權 MCP。
- 僅回覆授權操作者與已綁定的私有 Stream／Topic，不存取或推斷其他 Topic 或 WebUI 的對話內容。

## Skills

- 本實例透過 symlink 共用 WebUI 的選用清單（`state/zulip/workspace/skills` → `state/workspace/skills`，`installed_only=True`）。
- 明確呼叫語法為 `$技能名稱`（例如 `$brave-devtools-mcp`、`$personal-clear-writing`、`$unslop`）。
- **權限邊界仍以本實例為準**：即使讀得到某份 skill 說明，若該 skill 依賴 shell、一般檔案工具、WebUI 專屬 MCP（如 `agentgateway`、`serena`、`confirm`），在 Zulip 仍不可直接執行，必須明確回報受限原因。

## MCP 工具

- **`brave-devtools`**（限 5 項工具：`list_pages`、`new_page`、`take_snapshot`、`take_screenshot`、`close_page`）：
  - 沿用 Brave Beta 工作階段；需要截圖時呼叫 `take_screenshot` 並**省略 `filePath`**，透過 `message` 的 `media` 欄位附回原 Topic（單張 PNG，上限 8 MiB）。
  - 省略 `channel` 與 `chat_id` 以沿用原 Topic；驗收或操作完成後以 `close_page` 關閉本次新建的測試分頁。
- **`weather`**（`weather_forecast`）：
  - 唯讀即時天氣查詢（Open-Meteo）。僅將經緯度送出查詢，回覆時標明資料來源與查詢地點的時區／時段。

## 派工命令與附件規範

- 派工命令（`/devin`、`/omp`、`/codex`、`/claude`、`/kirocrew`）僅由通道層在授權的 `test-b` Topic 處理，共用單筆執行與 2000 字上限；失敗時直接回報錯誤原因，不擅自重送。
- PNG 附件輸入上限為單張 8 MiB、1600 萬像素；格式不符、超限或下載失敗時，在原 Topic 明確回報原因。

## RTK 說明

- WebUI 實例已啟用 `exec`，並透過 `rtk`（`/Users/edward_oo/.local/bin/rtk`）精簡指令輸出以節省 context window。
- 本 Zulip 實例**已停用** shell／`exec`，因此不會執行 `rtk` 或任何本機命令；若任務需要執行大量指令輸出分析，請明確告知操作者改至 WebUI 或授權派工入口處理。
EOF

check_or_apply() {
  local label="$1" src="$2" dst="$3"
  if [[ -f "$dst" ]] && cmp -s "$src" "$dst"; then
    echo "OK ($label): up to date ($dst)"
    return 0
  fi
  if [[ "$MODE" == "check" ]]; then
    echo "DRIFT ($label): $dst differs from generated output" >&2
    return 1
  fi
  local stamp
  stamp="$(date +%Y%m%d-%H%M%S)"
  umask 077
  mkdir -p "$BACKUP_ROOT/$stamp"
  if [[ -f "$dst" ]]; then
    cp "$dst" "$BACKUP_ROOT/$stamp/${label}-AGENTS.md"
    cmp -s "$dst" "$BACKUP_ROOT/$stamp/${label}-AGENTS.md"
  fi
  cp "$src" "$dst"
  cmp -s "$src" "$dst"
  echo "UPDATED ($label): $dst (backup in backups/instructions-sync/$stamp/)"
}

rc=0
check_or_apply "webui" "$TMP_DIR/webui-AGENTS.md" "$WEBUI_OUT" || rc=1
check_or_apply "zulip" "$TMP_DIR/zulip-AGENTS.md" "$ZULIP_OUT" || rc=1
exit "$rc"
