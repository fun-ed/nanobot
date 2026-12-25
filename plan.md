# Plan: nanobot local operations script and skills

## Goal
提供一個可從任意 current working directory 執行的 nanobot 維運腳本，集中處理 local WebUI 密碼輪替、gateway 狀態與設定檢查、Cloudflare Tunnel 檢查，以及整體 debug。workspace 以四個 skills 提供明確的操作入口，完成條件是腳本能使用部署根目錄的絕對解析路徑、密碼更新有備份與原子寫入、所有檢查不輸出 secrets，且唯讀檢查能回報可重現的狀態。

## Related issues
- Jira: N/A
- GitHub/Gitea: N/A

## Architecture / flow
```mermaid
flowchart TD
    User[Operator or nanobot skill] --> Script[scripts/nanobot-ops.py]
    Script --> Config[state/config.json]
    Script --> Gateway[nanobot gateway CLI]
    Script --> Health[localhost health endpoints]
    Script --> Tunnel[launchctl and cloudflared checks]
    Script --> Public[Cloudflare public endpoint]
    style Script fill:#dff0d8,stroke:#3c763d
    style Config fill:#dff0d8,stroke:#3c763d
```

## Scope

### May modify
- scripts/nanobot-ops.py
- scripts/test_nanobot_ops.py
- state/workspace/skills/nanobot-debug/SKILL.md
- state/workspace/skills/nanobot-changepassword/SKILL.md
- state/workspace/skills/nanobot-cloudflare-tunnel/SKILL.md
- state/workspace/skills/nanobot-gateway/SKILL.md
- state/workspace/.gitignore

### Must not modify
- upstream/**
- state/config.json
- state/zulip/config.json
- Cloudflare or LaunchAgent live configuration
- state/workspace/AGENTS.md

## Change classification
- Core: the script writes authentication configuration and controls a running gateway.
- Security review needed: yes, because it handles WebUI authentication and inspects a public Access endpoint.

## Constraints
- Python standard library only.
- Resolve the deployment root from the script path, with explicit path overrides available.
- Never print password, API key, token, cookie, authorization header, or raw Cloudflare configuration content.
- Password changes create a timestamped owner-only backup and atomically replace the configuration.
- Status and tunnel checks are read-only.

## Verification

### Setup
- Use the existing nanobot deployment under `/Users/edward_oo/temp/nanobot`.
- Run the script through `mise exec -- python3`.

### Automated checks
- `mise exec -- python3 scripts/test_nanobot_ops.py` — verifies config path independence, secret redaction metadata, and atomic password update.
- `mise exec -- python3 scripts/nanobot-ops.py --help` — verifies the command surface loads.

### Acceptance scenarios
1. Happy path — inspect deployment
   - Starting state: valid `state/config.json` and workspace present.
   - Action: run `debug` from a directory outside the deployment root.
   - Expected: the script finds the deployment, reports gateway/config/tunnel checks, and never prints secret values.
2. Password rotation — update local WebUI credential
   - Starting state: owner-readable `state/config.json`.
   - Action: run `change-password` and enter matching passwords interactively.
   - Expected: a verified timestamped backup exists, `tokenIssueSecret` changes, and file permissions remain owner-only.
3. Boundary case — missing or stopped service
   - Starting state: gateway or Cloudflare Tunnel is unavailable.
   - Action: run `gateway status` or `tunnel-check`.
   - Expected: the script returns a non-zero status with a concise failing check and no traceback or secret output.

- Stress / soak test: N/A
- Manual verification: after password rotation, reload localhost WebUI and sign in with the new password. Confirm public Cloudflare Access behavior separately.

## Evidence plan
- Screenshots: N/A, no UI changes.
- Performance report: N/A, the script is an operational helper with no performance target.

## Done definition
- [ ] Script and four skills are present.
- [ ] Script works from outside the deployment root.
- [ ] Automated checks pass.
- [ ] No secret values appear in normal output.
- [ ] No live configuration or services are changed during validation.

## Risks & rollback
- Risk: an operator can intentionally restart or stop the gateway through the script.
- Rollback: restore the timestamped config backup and start the gateway with the existing deployment command.

## Open questions
- None. Use the existing deployment paths and labels discovered from the workspace.
