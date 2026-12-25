# Zulip implementation review

Candidate `impl-r1`, round 1, SHA256 `5a3dde89aa992b03ba73a97614ca32d83659bf27b9273b5ac3075aba43eba399`.

| Round | Judge | Attempt | State |
| --- | --- | --- | --- |
| 1 | Anthropic | 1 | `OK / PASS_WITH_NOTES`, `acpx-dispatch-41756-c123c80943b7`, 7 findings, 0 blocking. OMP adapter verified the model at runtime. |

```bash
/Users/edward_oo/.agents/skills/acpx-dispatch/acpx-dispatch run --agent omp --model magpie/claude/claude-opus-5-5 --prompt-file /var/folders/6b/8wr2d49s6fz7fds0j_m__l5h0000gn/T//nanobot-zulip-implementation.DyZ3Xe/prompt.md --cwd /Users/edward_oo/temp/nanobot --profile persona-text --lifecycle fresh --timeout 115 --format json
```

| Finding | Disposition in impl-r2 |
| --- | --- |
| F-001. Future subscribers can see history. | `ACCEPTED_AND_FIXED`. Require protected history and test withholding after it changes. |
| F-002. The gateway strips the tool delivery marker. | `ACCEPTED_AND_FIXED`. Check for the core's completed-turn latency metadata. Exercise the real MessageTool callback and verify only the final reply is posted. |
| F-003. Poll retries lack backoff. | `ACCEPTED_AND_FIXED` for terminal authentication failures and capped exponential backoff. `DEFERRED_WITH_OWNER` for Retry-After handling in a live pilot. |
| F-004. No operator notice for unsupported outbound formats. | `ACCEPTED_AND_FIXED` for a local log on long replies, attachments and buttons. No extra rendered reply is part of the text pilot. |
| F-005. Stop cancels its caller's start task. | `REJECTED_WITH_EVIDENCE`. `ChannelManager._start_channel_task` creates a dedicated task. The real manager integration test and queue cleanup test exercise this contract. |
| F-006. Hosted smoke belongs behind an opt-in. | `ACCEPTED_AND_FIXED` for a protected-history case. The existing `NANOBOT_TEST_MAGPIE=1` skip condition keeps the hosted smoke opt-in. |
| F-007. Topic spelling is exact. | `REJECTED_WITH_EVIDENCE`. The reviewed plan explicitly requires exact names. The Zulip test verifies that a spelling variant does not enter the bus. |

Candidate impl-r2 also includes the package in the upstream channel inventory fixture and includes localized labels for the manifest's official documentation link.


Candidate `impl-r2`, round 2, SHA256 `6e65107d0b658414fc0a709d2f13b8ef31fff141815cebb84acf5a5d1020cc31`.

| Round | Judge | Attempt | State |
| --- | --- | --- | --- |
| 2 | Anthropic | 1 | `OK / PASS_WITH_NOTES`, `acpx-dispatch-48609-f19d6229da6b`, 7 findings, 0 blocking. OMP adapter verified the model at runtime. |

```bash
/Users/edward_oo/.agents/skills/acpx-dispatch/acpx-dispatch run --agent omp --model magpie/claude/claude-opus-5-5 --prompt-file /var/folders/6b/8wr2d49s6fz7fds0j_m__l5h0000gn/T//nanobot-zulip-implementation-r2.oQ719S/prompt.md --cwd /Users/edward_oo/temp/nanobot --profile persona-text --lifecycle fresh --timeout 115 --format json
```

| Finding | Disposition |
| --- | --- |
| F-001. Tool or provider failures may leave the operator without a reply. | `DEFERRED_WITH_OWNER`. The real gateway callback test verifies that the tool does not post or consume a subsequent final reply. Before live use, the pilot owner must validate an agent turn that uses the tool as its only reply and a provider failure. |
| F-002. Bot ownership and organization administrators are outside the subscriber check. | `NEEDS_HUMAN_DECISION`. Before enabling Cloud, the pilot owner verifies bot ownership and accepts the organization-level access. |
| F-003. Secret config round trip lacks evidence. | `ACCEPTED_AND_FIXED` in verification. The actual WebUI settings-save function, `save_config`, and `load_config` preserved the synthetic API key, exact topic, and operator ID. The isolated WebUI API reported the key as configured while omitting its value. |
| F-004. Additional authorization, polling and unsupported-output branches lack direct coverage. | `DEFERRED_WITH_OWNER`. The developer must cover terminal authentication, transient retries, archived/web-public streams, and unsupported outbound formats before Cloud rollout. Protected-history, membership, and source-move paths have regressions. |
| F-005. The hosted test fixes the local Magpie URL and Devin model. | `REJECTED_WITH_EVIDENCE`. The operator requested verification with the already-configured local Magpie and Devin SWE-2.1. The test runs only with `NANOBOT_TEST_MAGPIE=1`. |
| F-006. A failed audience lookup withholds that inbound message. | `DEFERRED_WITH_OWNER`. The current pilot logs and discards the message, advances the event cursor, and starts a fresh queue without replay after expiry. The operator can resend after restoring audience access. Confirm this behavior before Cloud rollout. |
| F-007. The manager might stop a channel before its `start()` runs. | `REJECTED_WITH_EVIDENCE`. `ChannelManager._stop_channel_runtime` cancels and awaits the stored channel start task even if channel-level `stop()` returns first. |

The local delivery contains the disabled Zulip package. Verification on impl-r2 passed Ruff, basedpyright, the WebUI build, and all 434 tests under `nanobot/channels/zulip/tests` and `tests/channels`, including two-topic restart and recall with hosted Devin and synthetic Zulip events. The workspace was compared byte-for-byte to the frozen implementation bundle. Live enablement still requires the pilot owner's approval and Zulip Cloud validation. The owner must also decide whether to allow link previews and accept exact topic matching and local-only failure logs.
