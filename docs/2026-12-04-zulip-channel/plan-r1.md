# Zulip channel for nanobot

Revision r1, review round 1. Upstream `45ea16e0265600a358611e1689496949383120ec`. Tracking issue N/A. The local operator owns the rollout, model choice, dedicated Zulip bot and access to the test stream. This is a high-risk design review because Zulip authorizes and delivers messages while nanobot owns persisted conversations and sends model input through a hosted provider. The first rollout uses synthetic text only in one private stream created for nanobot, with the operator and bot as its only subscribers.

## Decision

Use a native `nanobot/channels/zulip/` package. The pilot listens only to explicit operator messages in configured topic bindings and responds in the originating topic. One Zulip topic has one nanobot conversation and retains its history across gateway restarts. The numeric Zulip User ID remains the sender and authorization subject. A second topic gets a different session. Initial scope is a single operator in one private stream. Group conversations with other operators and DMs are outside pilot scope. If DMs are approved separately, use a distinct DM key namespace with realm and the numeric peer User ID, after validating the event represents exactly the bot and peer.

```mermaid
flowchart LR
    Z[Zulip event queue] --> R[Zulip runtime]
    R -->|sender ID, chat ID, session override| B[Message bus]
    B --> S[Session store and agent]
    S --> M[Magpie to Devin]
    S -->|original route and final response| R
    R -->|revalidate source and audience| ZO[Zulip send-message API]
    style R fill:#dff0d8,stroke:#3c763d
```

## Session and reply contract

| Input | Use |
|---|---|
| Canonical HTTPS realm origin and verified bot user ID | Scope every key to one Zulip bot installation. Encode the origin with lowercase SHA-256 hex. |
| Numeric `stream_id` | Stable stream identity. Use the name fetched from Zulip only for registration narrow when necessary. |
| Exact configured Zulip `subject` | Look up a binding by stream ID and exact server spelling. Reject empty or unconfigured values. Case variants that the server may treat as equivalent are intentionally out of scope until a verified comparison rule is available. Allow one exact spelling per topic in the pilot. |
| Binding ID | Explicit stable, lowercase ASCII identifier, unique within the stream. `zulip:v1:<realm-digest>:<bot-id>:stream:<stream-id>:topic:<binding-id>` is the session override. Validate format and reject duplicate IDs and assignments. |
| Numeric `sender_id` | Pass as a decimal string to `BaseChannel._handle_message` and its sender-based `allowFrom` gate. Require exactly one configured operator, with no wildcard. Ignore self, other senders and unsupported event types before admission. |
| Numeric message ID and original `subject` | Keep in trusted reply metadata, with the original stream ID and a process-local admission reference. Pass the decimal stream ID as `chat_id`. Never route from the session key or model text. |

At startup verify the bot identity, configured stream subscription, that the stream is private and that the only current subscribers are the bot and operator. Repeat audience verification before passing input to the model and immediately before sending. Fail closed on missing or inconclusive API data. For outbound, require a current-process admission reference for a gated inbound event and allow only one final text response per reference. Treat missing routing context and proactive or tool-driven delivery as ineligible. Verify the source message still has the original stream, exact topic and operator before POST. Use numeric stream ID for `to` and the original topic for `topic`. Zulip does not offer a conditional send tied to that message. A change after the checks can race with POST. The operator must suspend the channel before changing membership, deleting, resolving, renaming, or moving an enrolled topic. Keep the pilot synthetic to limit the consequence of a race.

A stopped operator can explicitly preserve history when renaming an entire topic within the same stream by changing the binding's subject and retaining its ID after reviewing the change. Use a fresh binding ID when reusing an old name, replacing a topic or moving it across streams. On an unexpected input spelling or a moved or renamed source, withhold the reply. Never auto-merge or migrate history. Scope deduplication to a bounded in-memory cache of admitted Zulip message IDs. Resume a healthy queue using its event cursor. On expired queue, register a fresh one without backfill. Log the gap and drop outstanding admission references on stop. On a send timeout where Zulip may have accepted the POST, surface an unknown outcome and avoid re-POSTing. This is best-effort delivery, with no durable replay or exactly-once claim.

## Package and operating scope

Add only the Zulip package, local setup and update support. The manifest supplies dependency-free discovery, supported config fields and a secret field for the bot key. `__init__.py` is inert. `runtime.py` runs the cancellable event loop with bounded request timeouts, queue recovery, `_handle_message` and `send`. Reuse the core HTTP client or declare a runtime dependency in the manifest if needed. Use a package-local WebUI contribution and existing settings form with locale files for the repo-supported locales. The gateway owns the runtime and auth checks. Settings configure bindings and credentials. Runtime tests live in `nanobot/channels/zulip/tests/`. This is a leaf integration with a security review. Core session, gateway, and settings API changes require a separate decision if package-only checks prove insufficient.

Use a dedicated nanobot instance and workspace with synthetic history. Disable shell execution, shared memory consolidation and tracing. Start without external MCP and confirm the actual registered tools and memory injected into model input. The session key separates conversation transcripts. Other nanobot facilities can expose workspace or session data. The pilot owner and bot are the shared audience across enrolled topics. If the operator needs a privacy boundary between topics or wants to use real data, first demonstrate effective isolation of tools, memory, history access and hosted-model data handling. The request path to `127.0.0.1:3425/v1` forwards to hosted Devin. Keep credentials out of logs, transcripts and exported WebUI settings. Test with a dedicated bot and synthetic fixtures before enabling replies in Zulip Cloud.

## Alternatives and rollback

Stream-only keys merge unrelated topic transcripts. Raw topic text can collide when legacy filesystem names are sanitized. Hashing a topic name fixes filename encoding but changes the session key on rename and can reopen old history after name reuse. The independent advisor proposed a persistent slot table and automatic rebinding on verified full-rename events. Explicit binding IDs retain the useful separation without another write store or automatic rename/move policy. A separate KiroCrew-style bridge would duplicate the gateway lifecycle and require an extra delivery service.

Disable the package and stop its poller to roll back. Leave existing Zulip messages and nanobot session data in place. Keep the working source snapshot by SHA. Fetch updates with `sync-upstream.sh` through `gh api`, stage the package and rerun channel and WebUI checks before switching to a new upstream SHA. Keep the old SHA and state backup before any release that can migrate runtime data. There is no imported KiroCrew history.

## Verification before live enablement

1. Discovery and lifecycle. `nanobot plugins list` lists Zulip without importing the runtime. Configure through the existing WebUI, verify secret redaction and only the reviewed fields. Start the isolated gateway, expire its queue in a fixture, verify it re-registers without replay and stops while polling. Use a new dedicated bot and stream for a later authorized Cloud test.
2. Session continuation and separation. Admit two named topics in a synthetic private stream. Send a different nonce in each, restart the gateway, then request recall in each topic. Assert separate session keys and same-topic histories at the bus and persisted-session boundaries. Verify replies against Zulip stream IDs, subjects and message IDs. Cover a stream display-name rename, duplicate binding rejection and a case variant that is deliberately unconfigured.
3. Authorization and delivery. Inject non-operator, own-bot, wrong-stream, unknown-topic and duplicate events. Expect zero bus messages and sends. Start a pending response, then change source topic or stream or add a subscriber. Expect no reply. Simulate expired queue, lost send response, missing route, cancellation and untrusted proactive output. Assert no replay or fallback to a different topic. Inspect model requests for transcript separation and confirm effective tool exposure before any live pilot.
4. Run focused Python tests with `mise exec -- uv run --no-sync pytest -q nanobot/channels/zulip/tests tests/channels` in a development environment. Build the WebUI with the repository lockfile, run its channel settings checks and capture the Zulip settings screen without credentials. Run a real Cloud send and API readback only after the operator approves the private synthetic test. No performance target.

## Evidence and open decisions

- Upstream `docs/channel-package-guide.md` defines package discovery, lazy imports, `start`/`stop`/`send`, web contribution and local tests. `nanobot/channels/base.py:339` supplies explicit session override and authorization. `nanobot/bus/events.py:46` resolves the override. `nanobot/agent/loop.py:1494` uses the resolved session key for the turn. `nanobot/agent/turn_delivery.py:168` owns reply routing. `nanobot/session/location.py:229` shows legacy filename sanitization. `nanobot/channels/dingtalk/manifest.py` is a native manifest example.
- Zulip sources are the public [message read](https://zulip.com/api/get-messages), [event registry](https://zulip.com/api/register-queue), [events](https://zulip.com/api/get-events), [subscribers](https://zulip.com/api/get-subscribers), and [message send](https://zulip.com/api/send-message) contracts. Live test must confirm that a bot has sufficient permission to verify exact subscriber membership and read back the original message. If either check fails, leave live replies disabled.
- Local reference evidence from KiroCrew: the bridge maps a numeric stream and configured Topic to an independent slot, while authorization and send destination stay distinct. Its private code and realm details are outside external review. The operator must approve the package implementation and eventual live use with a dedicated bot and test stream. Existing KiroCrew bot and stream are not assumed available for nanobot.
