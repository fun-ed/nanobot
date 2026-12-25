# Zulip 設計審查

- 候選稿 r1，第 1 輪，SHA256 `12699f637d3141bba2e14f76c284b0e6fd7f2fb60ba7fcd959df6d06143f7724`。
- 風險 High。跨 Zulip、nanobot 持久化 Session 與模型服務。
- 顧問使用 `magpie/claude/claude-sonnet-5-5`，OMP adapter 執行時已比對模型。候選稿採用獨立目的地與 Session、數字身分、延後回覆重驗、無回填的 queue 恢復。固定綁定取代顧問提議的動態 SQLite 對照表。

| 輪次 | Judge | 嘗試 | 狀態 |
| --- | --- | --- | --- |
| 1 | Anthropic | 1 | `OK / PASS_WITH_NOTES`。5 項發現，0 項阻擋。Session `acpx-dispatch-7144-4e7533046a5d`。OMP adapter 執行時已比對 `magpie/claude/claude-opus-5-5`。 |

```bash
/Users/edward_oo/.agents/skills/acpx-dispatch/acpx-dispatch run --agent omp --model magpie/claude/claude-opus-5-5 --prompt-file /var/folders/6b/8wr2d49s6fz7fds0j_m__l5h0000gn/T//nanobot-judge-r1.wzMRQG/prompt.md --cwd /Users/edward_oo/temp/nanobot --profile persona-text --lifecycle fresh --timeout 90 --format json
```

| 發現 | 處置 |
| --- | --- |
| F-001。系統訊息可能使用 stream 層級的 Session。 | `ACCEPTED_PENDING`。試行前查核 spawn、cron、heartbeat 與外部 MCP 的實際啟用狀態。測試系統輸入不建立 stream 共用 Session。若套件或現有設定無法阻擋，暫停試行並另審核心改動。 |
| F-002。進度或工具訊息可能先耗掉一次性回覆資格。 | `ACCEPTED_PENDING`。關閉 streaming、進度及工具提示，依實際 outbound 事件契約驗證最終回覆。測試前置訊息和 message tool 送出都不消耗回覆資格。 |
| F-003。確認未授權發訊者也無法觸發 pairing 回覆。 | `ACCEPTED_PENDING`。把 pairing 納入現有的「零 bus、零發送」測試。 |
| F-004。建議縮減 DM、更新與 WebUI 的範圍。 | `REJECTED_WITH_EVIDENCE`。使用者明列 WebUI 和 `gh api` 更新。照官方套件指南重用設定表單，本輪的同步工具已獨立交付。DM 在候選稿中僅記錄日後的命名規則，試行不實作。 |
| F-005。正常停止時可主動清除 Zulip queue。 | `DEFERRED_WITH_OWNER`。實作者查核 Zulip 刪除 queue 的 API，決定是否以既有 HTTP timeout 執行，逾時則依 queue 自動過期。 |

Judge 使用 `persona-text`。審查範圍為候選稿及附上的公開上游摘錄。Lead 已讀回上游 Session 與路由程式碼，並確認現行 transcripts 由 SQLite 保存。私有 KiroCrew 程式、Zulip Cloud 權限和實機對話尚未經 Judge 查證。候選稿保持原 SHA256。進入實作前，請操作者確認剩餘事項、合成資料試行範圍和 hosted 模型流向。
