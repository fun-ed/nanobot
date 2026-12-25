# nanobot 專案規則

- 本專案的瀏覽器操作與 WebUI、Cloudflare Access、Zulip Cloud 驗收一律使用 `brave-devtools` MCP 和 Brave Beta。若 Brave Beta 未開啟，先執行 `open -a '/Applications/Brave Browser Beta.app'`，再用 `list_pages` 確認連線。若 Brave 要求遠端偵錯同意，由操作者在瀏覽器核准。輪到瀏覽器驗收時，沿用 Brave Beta 工作階段。
- 變更部署、模型或登入前，先讀[專案規格](docs/nanobot-spec.md)。設定、下載或輪替 Zulip Bot 憑證，以及驗收、排錯和停用 Zulip Cloud 時，依 [Zulip Cloud SOP](docs/2026-12-04-zulip-channel/cloud-sop.md) 執行。
