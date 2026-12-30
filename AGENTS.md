# nanobot 專案規則

- 本專案的瀏覽器操作與 WebUI、Cloudflare Access、Zulip Cloud 驗收一律使用 `brave-devtools` MCP 和 Brave Beta。升級開工先掛載 MCP 並呼叫 `list_pages` 確認既有分頁；若 Brave Beta 未開啟，先執行 `open -a '/Applications/Brave Browser Beta.app'`。若 Brave 要求遠端偵錯同意，由操作者在瀏覽器核准。切換後沿用 Brave Beta 工作階段完成驗收。
- 變更部署、模型或登入前，先讀[專案規格](docs/nanobot-spec.md)與 [README](README.md)。設定、下載或輪替 Zulip Bot 憑證，以及驗收、排錯和停用 Zulip Cloud 時，依 [Zulip Cloud SOP](docs/2026-12-04-zulip-channel/cloud-sop.md) 執行。
- **Python 版本鎖定 3.13（禁止預設用 3.14／3.15）**：`mise` 的 3.14.10 與 3.15.3 皆預設開啟 `sys._jit` 與 `--with-tail-call-interp`；建立或重建 `.venv` 時必須指定 Python 3.13，`sync-upstream.sh --activate` 會自動攔截非 3.13 與 import 來源錯誤（詳見 [2026-12-25 紀錄](docs/2026-12-25-compaction-timeout-and-rtk.md)）。
- **RTK 與工作區指引同步**：WebUI `shell.py` 已內建 RTK 自動改寫（`NANOBOT_RTK_REWRITE=0` 可停用），Zulip 維持停用 shell/`exec`。變更技能、MCP 或隔離規則後執行 `./sync-workspace-agents.sh --check`。
- **每次升級後必做文件與 repo 對齊**：確認本機 patch（RTK 自動改寫、`_handle_error` traceback log）狀態，對齊 `README.md`、`AGENTS.md`、`docs/nanobot-spec.md` 與相關 `docs/`，驗收通過後以乾淨去敏暫存目錄 commit／push 至 `fun-ed/nanobot`。
