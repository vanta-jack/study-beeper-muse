# Universal Muse Bridge Specification & Schematic

> [!Note]
> Every claim in this specification is tagged by evidence level:
> - **Verified live** — executed against production Muse or Beeper in this study (2026-12-03 and/or 2026-12-14).
> - **Recovered from bundle** — extracted directly from the shipped `muse.ai` JS bundle (2026-12-14), not yet executed live.
> - **Inferred / Designed** — architectural inference about Beeper's server internals or design specification for downstream adapters.

This document specifies the **transport-agnostic Muse bridge core** derived from reverse-engineering Beeper's `muse` bridge and the `muse.ai` web client. Any downstream channel adapter (Slack, Telegram, Discord, Matrix, CLI) implements the adapter contract at the bottom of this spec on top of one shared Muse Core.

---

## 1. End-to-End Architecture Schematic

```text
+---------------------------------------------------------------------------------+
|                         CHANNEL ADAPTER (Slack / Telegram / Matrix / ...)       |
|  - Maps channel conversations/threads <-> Muse session_id (UUID)                |
|  - Debounces delta.text_append -> channel message edits / native stream         |
|  - Renders egress.approvals -> interactive buttons -> egress.approval.decide    |
|  - Runs per-user onboarding (email+OTP or frl_access_token) -> CredentialStore  |
+----------------------------------------+----------------------------------------+
                                         | Adapter Contract (Section 6)
+----------------------------------------v----------------------------------------+
|                              MUSE CORE (per-user runtime)                       |
|                                                                                 |
|  [1] Credential & Session Manager (Encrypted Store)                             |
|      hatch_sess (+ hatch_gw, hatch_vml)  <-- OTP / cookies / frl_access_token   |
|                                                                                 |
|  [2] HTTP Control Plane (https://muse.ai, browser sec-fetch/sec-ch-ua headers)  |
|      POST /api/auth/check        -> outcome: "validated"                        |
|      GET  /                      -> SSR vms[0].{vmId, vmName, gatewayUrl}       |
|      POST /api/hatch/vm/wake     -> wake_requested                              |
|      POST /api/hatch/token       -> {token, notary_token}                       |
|                                                                                 |
|  [3] Noise Transport & Stream Multiplexer                                       |
|      wss://hatch.metaaivm.com/v1/noise?vm_id&auth_token&notary_token            |
|          &app_id=hatch-web&app_version=2&request_id                             |
|      Handshake: Noise_XX_25519_AESGCM_SHA256                                    |
|        msg1{1: client_nonce[32]} -> msg2(attestation | rv_challenge) -> msg3    |
|      Transport: AES-GCM(ad="") over NoiseTransportFrame (max 65,489 B x 256)    |
|      Mux: ServiceRequest / ServiceResponse -> ServiceFrame{stream_id, kind}     |
|      Codec: zstd response decompression; unary JSON or NDJSON event streams     |
|                                                                                 |
|  [4] RPC & Event Dispatcher                                                     |
|      Unary: sessions.*, chat.history*, chat.cancel, chat.mark_seen,             |
|             session.*, egress.approvals, egress.approval.decide, identity       |
|      Subscriptions (NDJSON): chat.subscribe, chat.stream, identity.subscribe    |
+----------------------------------------+----------------------------------------+
                                         | Encrypted Noise-over-WSS
+----------------------------------------v----------------------------------------+
|                    MUSE GATEWAY (hatch.metaaivm.com)                            |
|               Stateless ciphertext relay -> Account's Dedicated CVM             |
+----------------------------------------+----------------------------------------+
                                         |
+----------------------------------------v----------------------------------------+
|                    PER-ACCOUNT MUSE VM (Confidential VM)                        |
|   Services: daemon(0) | sentinel(1) | vault(2) | authd(3) | ssh_access(4) | ... |
|   State: primary chat + side chats (UUID threads), memory, approvals, tools     |
+---------------------------------------------------------------------------------+
```

### How Beeper Maps Onto This Model (Verified live, 2026-12-14)

Live inspection of Beeper Cloud's `muse` bridge (`megabridge` / `mautrix`, `@musebot:beeper.local`) on a newly connected Muse account confirms its Matrix projection:

| Muse concept | Beeper Matrix projection (verified live) |
| --- | --- |
| Muse account | `remote_id`: `owner:<sha256-hex>`; personal Matrix Space (`type: m.space`, `id: __personal_filtering_space__`) |
| Muse assistant identity | Ghost user `@muse_assistant=<sha256-hex>:beeper.local` (`displayname: Muse`) |
| Main chat (`is_primary: true`) | DM portal room (`com.beeper.room_type: dm`), `m.bridge.channel.id`: `primary:<sha256-hex>` |
| Side chats (`is_thread: true`) | Separate portal rooms in the same space, keyed by session UUID (reported + inferred from `sessions.list`) |
| Multi-session auth | Multiple Beeper accounts can connect to one Muse account simultaneously without registering a device (reported) |

---

## 2. Authentication & Session Lifecycle

All four login flows advertised by Beeper's bridge (`cookies`, `email`, `native_session`, `renewable_session`, **verified live**) converge on the same web session cookie `hatch_sess` (plus optional `hatch_gw`, `hatch_vml`):

| Flow | Mechanism | Evidence |
| --- | --- | --- |
| `email` (headless OTP) | `POST https://muse.ai/api/auth/native/send-otp` `{contact_point, region}` → human relays 6-digit code → `POST /api/auth/native/confirm-otp` → sets `hatch_*` cookies | Verified live (capture) |
| `cookies` / `native_session` | User supplies `hatch_sess` (+ optional `hatch_gw`, `hatch_vml`) directly | Verified live (bridge flows + client) |
| `renewable_session` | `POST https://muse.ai/hatch/session/bootstrap/` (`application/x-www-form-urlencoded`, body `frl_access_token=<token>`) mints/refreshes `hatch_*` cookies | Recovered from bundle (`2f5x3q2w3t1p-.js`) + bridge flows |

### Required HTTP Headers (Verified live)

`https://muse.ai/api/*` rejects bare HTTP clients with **HTTP 403** unless browser-shaped headers are sent:
- `User-Agent` (Chrome UA)
- `Sec-Fetch-Site: same-origin`, `Sec-Fetch-Mode: cors`, `Sec-Fetch-Dest: empty`
- `Sec-CH-UA`, `Sec-CH-UA-Mobile`, `Sec-CH-UA-Platform`
- `Origin: https://muse.ai`, `Referer: https://muse.ai/`

---

## 3. Control Plane & Encrypted Transport Wire Spec

### 3.1 Control Plane Sequence (Verified live)

1. **Validate session:** `POST https://muse.ai/api/auth/check` → `200 {"outcome": "validated", ...}`.
2. **Discover VM:** `GET https://muse.ai/` (HTML SSR) → parse `vms[0].{vmId, vmName, gatewayUrl}`.
3. **Wake VM:** `POST https://muse.ai/api/hatch/vm/wake` with `{vm_id, retry_count?}` → `200 {"result": "wake_requested", ...}`. (The web client also passes optional telemetry fields `connect_attempt_id`, `wake_trigger`, `open_id`, `away_ms`; **recovered from bundle**.)
4. **Mint gateway token:** `POST https://muse.ai/api/hatch/token` with `{vmAddress: gatewayUrl, vmName, force_refresh?}` → `200 {"token": "<jwt>", "notary_token": "<jwt>"}`.
5. **Open WebSocket:**
   ```text
   wss://hatch.metaaivm.com/v1/noise
     ?vm_id=<vmId>
     &auth_token=<token>
     &notary_token=<notary_token>
     &app_id=hatch-web
     &app_version=2
     &request_id=<uuid>
   ```

### 3.2 Noise XX Handshake (Verified live, with documented gaps)

- **Pattern:** `Noise_XX_25519_AESGCM_SHA256` (prologue = empty).
- **Message 1 (Client → VM):** payload = protobuf `{1: client_nonce[32]}`.
- **Message 2 (VM → Client):** payload is one of:
  - **Standard** (verified live): SEV-SNP attestation blob.
  - **RV Challenge** (recovered from bundle, unimplemented): `{1: attestation, 2: state, 3: vm_nonce, 4: vm_proof, 5: chip_binding}`.
- **Message 3 (Client → VM):** empty payload on standard path; recovery-key + notary-token proof on RV challenge path.
- **Transport split:** two AES-256-GCM `CipherState`s (`ad = ""`), 64-bit little-endian nonces.

> **Security Gate (Known Gap):** The read-only research client does **not** verify the AMD SEV-SNP attestation in `msg2` or pin the responder's static key. Any production or multi-user write-capable bridge **must** verify `msg2` attestation before sending user messages or credentials.

### 3.3 Protobuf Framing & Multiplexing (Verified live)

Schemas live in `proto/noise_transport.proto` and `proto/noise_envelope.proto`:

1. **Chunking (`NoiseTransportFrame`):** Every binary WebSocket message post-handshake is AES-GCM ciphertext of one `ingress_rev_proxy.NoiseTransportFrame { chunk_id, chunk_index, total_chunks, payload }`.
   - `MAX_CHUNK_BYTES = 65,489`
   - `MAX_CHUNKS = 256`
2. **Service Envelope:**
   - Client → VM: `hatch.noise.ServiceRequest { service, payload: ServiceFrame }`
   - VM → Client: `hatch.noise.ServiceResponse { payload: ServiceFrame }`
   - Services: `daemon (0)`, `sentinel (1)`, `vault (2)`, `authd (3)`, `ssh_access (4)`, `yolk (5)`.
3. **Stream Frames (`ServiceFrame`):**
   - `stream_id`: monotonic uint64 per connection (web client caps at `maxPendingRequests = 100`, `maxPendingStreams = 128`, `streamIdleTimeoutMs = 300_000`; **recovered from bundle**).
   - `oneof kind`:
     - `request`: `ApplicationRequest { verb, path, headers[], body, end_body }`
     - `response`: `ApplicationResponse { status, headers[], body, end_body }`
     - `body_chunk`: `BodyChunk { data, end_body }`
     - `reset`: `StreamReset { reason }`
4. **Compression:** Responses with `content-encoding: zstd` are zstd-decompressed (verified live).

### 3.4 Three Response Modes (Unary verified live; Streaming recovered from bundle)

| Route `streamMode` | Wire behavior | Payload format |
| --- | --- | --- |
| *(none / unary)* | `response` (+ optional `body_chunk`s until `end_body=true`) | JSON `{ok: true, result: ...}` or direct JSON object |
| `"records"` | `response` + streaming `body_chunk`s | NDJSON (`\n`-delimited JSON objects) |
| `"subscription"` | `response` + long-lived `body_chunk`s until `reset` or close | NDJSON: Line 1 is either an explicit ack (`{ok: true, result: ...}`) or an implicit first event (`type == "event"`); subsequent lines are event objects |

### 3.5 WebSocket Close Codes (Recovered from bundle)

| Code | Meaning | Bridge Core Action |
| --- | --- | --- |
| `4003` | `noise_handshake_failed` | Refresh gateway token; re-handshake |
| `4004` | `decrypt_error` | Tear down socket; reconnect |
| `4006` | Fatal transport error | Reconnect with backoff |
| `4007` | `cvm_readiness_failed` | Re-run `POST /api/hatch/vm/wake` + retry |
| `4008` | `chat.subscribe` lost / timed out | Reconnect and resubscribe from last `seq` |
| `4009` | Request timeout | Retry idempotent read; surface error on write |
| `4010` | Shared subscription ended | Reconnect and resubscribe |
| `4011` | Invalid subscription record | Log + reconnect |

---

## 4. Core RPC & Event Contract

Of the 457 routes in `rpc-routes.jsonl`, a full-parity chat bridge (main chat + side chats + streaming + approvals + presence) needs only **~18 routes**.

### 4.1 Sessions & History (`service: daemon`)

| Method | Verb & Path | Request Payload | Response / Notes | Evidence |
| --- | --- | --- | --- | --- |
| `sessions.list` | `GET /api/session/list` | `{view?: "archived"}` | `{sessions: [{session_id, title, snippet, is_primary, is_thread, archived, pinned, status, unread_count, can_send_messages, can_send_actions, created_at_ms, updated_at_ms}]}` | Verified live |
| `sessions.get` | `GET /api/session/list/{id}` | `{id}` | Single session object | Recovered from bundle |
| `chat.history` | `GET /chat/history` | `{limit, session_id?, before_seq?, after_seq?, transcript_mode?}` | `{chat_events: [...], has_more: bool}` | Recovered from bundle |
| `chat.history_window` | `GET /chat/history-window` | `{anchor_seq, before_limit, after_limit, session_id?}` | `{chat_events: [...], has_older: bool, ...}` | Recovered from bundle |
| `chat.mark_seen` | `POST /api/chat/{thread_id}/seen` | `{thread_id}` (`"main"` for primary or `session_id`) | Marks unread count 0 | Recovered from bundle |
| `session.start` | `POST /session/start` | *(bundle route; web client also creates side chats via `chat.stream` in draft mode returning `session_id`)* | Creates a side-chat thread | Recovered from bundle |
| `session.rename` | `POST /session/rename` | `{session_id, title}` *(verify body live before production)* | Renames side chat | Recovered from bundle |
| `session.delete` | `POST /session/delete` | `{method: "/api/session/delete", session_id}` | Cancel active run first (`chat.cancel`), then delete | Recovered from bundle |
| `session.archive` / `unarchive` | `POST /session/archive`, `/session/unarchive` | `{session_id}` | Archives / restores side chat | Recovered from bundle |
| `session.pin` / `unpin` | `POST /session/pin`, `/session/unpin` | `{session_id}` | Pins / unpins side chat | Recovered from bundle |

### 4.2 Sending, Streaming & Live Subscriptions (`service: daemon`)

| Method | Verb & Path | Mode | Request Payload (Recovered from bundle) |
| --- | --- | --- | --- |
| `chat.stream` | `POST /chat/stream` | `subscription` | `{items: [{type: "text", text: "..."}, ...], node_id: "<device_uuid>", session_id?: "<thread_uuid>", capabilities: ["chat_cancel", "delta_stream", ...], timezone?, metadata?}` |
| `chat.subscribe` | `POST /chat/subscribe` | `subscription` (30s ack timeout) | `{after_stream_seq: <int>, after_chat_event_seq: <int>, capabilities: [...], session_id?: "<thread_uuid>"}` |
| `chat.stream_events` | `POST /chat/stream-events` | `subscription` | Live event stream for active generation |
| `chat.cancel` | `POST /chat/cancel` | unary | `{session_id?}` → `{cancelled: bool}` |
| `identity` | `GET /identity` | unary | `{}` → assistant name + avatar |
| `identity.subscribe` | `POST /identity/subscribe` | `subscription` | `{}` → pushes `identity.updated` events |

#### `chat.stream` Ack & NDJSON Event Envelope (Recovered from bundle)

- **Ack object:** `{message_id, reply_to_message_id?, session_id?}`.
- **Event envelope:** `{"type": "event", "event": "<name>", "payload": {...}, "seq": <int>, "ts_ms": <int>}`.
- **Key events a bridge handles:**

| Event name | Payload fields | Bridge action |
| --- | --- | --- |
| `delta.message_start` | `{message_id, reply_to_message_id, message_seq, seq, metadata?: {started_at_ms}}` | Open outbound stream handle for `message_id` |
| `delta.text_append` | `{message_id, text, message_seq, seq}` | Append `text` to buffer; schedule debounced edit/chunk |
| `delta.tool_start` / `delta.tool_done` | `{message_id, chat_event_seq, seq, ...}` | Optional typing / tool-status indicator |
| `delta.message_done` | `{message_id, status: "completed"\|"failed"\|"interrupted", content?, message_seq, seq}` | Flush final text; close stream handle |
| `delta.message_removed` | `{message_ids: [...], transcript_revision}` | Remove / tombstone placeholder message |
| `message.assistant` | `{message_id, seq, payload: {content, widgets, state, ...}}` | Canonical final assistant message (reconcile with streamed buffer) |
| `message.user` | `{message_id, seq, payload: ...}` | Cross-client echo (ignore if originated by this bridge; render if sent from muse.ai web/mobile) |
| `agent.status` | `{agent_id?, decoration?, activity_code?}` | Update typing / thinking status |
| `identity.updated` | `{name?, avatar?}` | Update bot display name / avatar |

### 4.3 Approvals / Human-in-the-Loop (`service: sentinel`)

| Method | Verb & Path | Request Payload (Recovered from bundle) |
| --- | --- | --- |
| `egress.approvals` | `GET /approvals` | `{}` → `{pending_approvals: [...]}` (or `{pending: [...]}`) |
| `egress.approval` | `GET /approvals/{approval_id}` | `{approval_id}` → single approval detail (`serverPresentation`, `decisionOptions`, `candidates`) |
| `egress.approval.decide` | `POST /approvals/{approval_id}/decide` | `{approval_id, decision, allow_always_scope?, credential_id?, ...}` |

- **Approval statuses:** `pending`, `approved`, `denied`, `timed_out`.
- **Decision enum:** `allow_once`, `allow_session`, `allow_always`, `deny_always`, `deny`.
- **Scope enum (for `allow_always` / `deny_always`):** `destination`, `destination_domain`, `entity`, `connector_all_actions`, `recipient`.

---

## 5. Connection Pool, Cursors & Failure Recovery (Designed)

Because waking a Muse VM and running Noise XX takes seconds, the Muse Core maintains **one persistent WebSocket per active user**:

1. **Warm connection pool:** Keyed by `user_id`. Idle connections can sleep after N minutes; incoming channel messages transparently trigger `vm/wake → token → Noise XX → chat.subscribe`.
2. **Cursor persistence:** Persist `(last_stream_seq, last_chat_event_seq)` per `(user_id, session_id)` in durable storage. On reconnect, pass them to `chat.subscribe` so missed messages are replayed without gaps or duplicates.
3. **Echo suppression:** Track `requestId` / accepted `message_id` for messages sent through the bridge so `message.user` events echoed back from the VM are not duplicated in the channel, while messages sent from `muse.ai` or Beeper *are* mirrored into the channel.
4. **Idempotent retries:** Retry `vm/wake` + `token` on `4007`/`4003`; never auto-retry `egress.approval.decide` without confirming the approval is still `pending`.

---

## 6. Channel Adapter Contract (Transport-Agnostic Interface)

Every transport port (Slack, Telegram, Discord, Matrix) implements six small interfaces against Muse Core:

```text
interface ChannelAdapter {
  // 1. Conversation mapping
  resolveMuseSession(channelCtx)           -> { user_id, session_id | "main" | "new_thread" }
  ensureChannelTarget(user_id, session)    -> channelCtx   // create thread/topic/room for a side chat

  // 2. Outbound streaming
  openReplyStream(channelCtx, message_id)  -> StreamSink   // returns handle for debounced edits/chunks
  appendReplyDelta(sink, text_chunk)       -> void
  finalizeReply(sink, final_content, status) -> void

  // 3. Cross-client user echo & presence
  mirrorUserMessage(channelCtx, msg)       -> void
  setStatus(channelCtx, status_text)       -> void         // typing / thinking / waking VM
  updateIdentity(user_id, name, avatar)    -> void

  // 4. Approvals (HITL)
  renderApproval(channelCtx, approval)     -> prompt_ref   // interactive buttons
  resolveApproval(prompt_ref, decision)    -> void         // replace buttons with decided state

  // 5. Onboarding (user-owned accounts only)
  promptEmail(user_id)                     -> email
  promptOtp(user_id)                       -> code_6digit
}
```

### Cross-Channel Mapping Summary

| Concept | Beeper / Matrix (observed) | Slack (see `slack-port-schematic.md`) | Telegram |
| --- | --- | --- | --- |
| Main chat | DM portal room (`primary:<hash>`) | App DM / Assistant thread | Private DM or General topic |
| Side chats | Separate portal rooms in Space | DM threads (or private channels) | Forum topics in private supergroup |
| Streaming | Message edits | Debounced `chat.update` or `chat.*Stream` | Debounced `editMessageText` |
| Approvals | Bridge bot message / reactions | Block Kit interactive buttons | Inline keyboard buttons |
| Identity | Ghost user `@muse_assistant=...` | Bot profile / custom `username` + `icon_url` | Bot profile |

---

## 7. Evidence & Gap Ledger

| Area | Status | Notes |
| --- | --- | --- |
| Auth check, VM discovery, wake, token, Noise XX, protobuf framing, zstd, `sessions.list` | **Verified live** | Passed 2026-12-03 and 2026-12-14 on two accounts |
| Beeper bridge login flows + Matrix room/space/ghost structure | **Verified live** | Observed 2026-12-14 via `api.beeper.com` + Matrix state |
| `chat.stream`, `chat.subscribe`, NDJSON event envelope, `delta.*` / `message.*`, `egress.approval.decide`, `frl_access_token` bootstrap | **Recovered from bundle** | Exact payloads extracted from 2026-12-14 bundle; not yet executed live (repo stays read-only until write tests are authorized) |
| `session.start`, `session.rename`, `session.archive`, `session.pin` exact bodies | **Partial (bundle routes only)** | Routes confirmed; exact JSON keys need a live write-path capture or deeper UI bundle trace |
| AMD SEV-SNP attestation verification (`msg2`) | **Known gap** | Documented; mandatory before production write/multi-user deployment |
| RV-challenge handshake (`msg2` field 2) | **Known gap** | Unimplemented; every observed run took the standard path |
