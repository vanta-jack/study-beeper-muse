# Slack Port Schematic — Muse Bridge Adapter

> [!Note]
> This is a **design schematic** built on top of [`universal-spec.md`](universal-spec.md).
> No Slack adapter code has been implemented or run yet; protocol claims inherit the evidence tags
> (verified live vs. recovered from bundle vs. known gaps) in `universal-spec.md`.

---

## 1. System Topology

```text
+----------------------------------+        Socket Mode (dev) or HTTPS Events API (prod)
|          SLACK WORKSPACE         | <=================================================>
|  - App DM (main chat + threads)  |   message.im, assistant_thread_started,
|  - Slash commands (/muse ...)    |   block_actions (approvals / stop), view_submission
|  - Block Kit modals & buttons    |
+----------------------------------+
                |
                v
+--------------------------------------------------------------------------------------+
|                                SLACK ADAPTER SERVICE                                 |
|  - Verifies Slack signing secret / Socket Mode app token                             |
|  - Maps (team_id, slack_user_id) -> Muse Core user_id                                |
|  - Maps (channel_id, thread_ts)  <-> Muse session_id (UUID)                          |
|  - Debounces delta.text_append   -> chat.update (800-1200ms) or chat.*Stream         |
|  - Renders egress.approvals      -> Block Kit actions -> egress.approval.decide      |
|  - Runs /muse connect modal      -> Muse email + 6-digit OTP -> Encrypted Store      |
+------------------------------------------+-------------------------------------------+
                                           | ChannelAdapter Contract (universal-spec §6)
+------------------------------------------v-------------------------------------------+
|                               MUSE CORE POOL (Python / Go)                           |
|  - 1 persistent Noise XX WebSocket per active user (auto-wake on demand)             |
|  - Persists (after_stream_seq, after_chat_event_seq) per session                     |
|  - Reconnects & backfills on close codes 4003-4011                                   |
+------------------------------------------+-------------------------------------------+
                                           | wss://hatch.metaaivm.com/v1/noise
                                           v
                                  Per-User Muse CVM
```

---

## 2. Mapping Muse Chats & Side Chats to Slack

Slack offers three ways to represent Muse's **1 main chat + N side chats (`is_thread: true`)**:

| Pattern | Main chat | Side chats | Pros | Cons |
| --- | --- | --- | --- | --- |
| **A. App DM + Threads** *(Recommended default)* | Top-level messages in the App's 1:1 DM (`im`) | Each side chat = one thread (`thread_ts`) in that DM; root message holds the side-chat title | Works on every Slack plan; zero channel clutter; native thread list mirrors Beeper's side chats | Thread titles are root-message text (no sidebar rename without editing root) |
| **B. Slack AI Assistant Panel** *(Optional enhancement)* | Default Assistant thread | Each new Assistant thread = a Muse side chat; supports native `assistant.threads.setTitle` & `setStatus` | Cleanest native UX (dedicated split-pane, thinking status, auto-titles) | Requires enabling Slack's AI Apps (`assistant:write`) feature on the workspace |
| **C. Dedicated Private Channels** | `#muse-main` | `#muse-<slug>` per side chat | First-class sidebar channels, pins, archiving map 1:1 to `session.archive`/`pin` | Requires `groups:write`, noisy for many short side chats |

**Recommended strategy:** Implement **Pattern A (App DM + Threads)** as the baseline adapter, and optionally enable **Pattern B (Assistant Panel)** on workspaces that support `assistant:write`. Both share the exact same `(channel_id, thread_ts) <-> muse_session_id` lookup table.

### Routing Rules (Pattern A)

- **Top-level message in App DM (`thread_ts` absent):** routes to Muse's primary session (`is_primary: true`, `session_id` omitted or primary UUID).
- **Reply inside a DM thread (`thread_ts` present):**
  - If `(channel_id, thread_ts)` is mapped to a Muse `session_id`, sends `chat.stream` with `session_id`.
  - If unmapped (user started a fresh thread from a prompt or `/muse new <title>`), starts a new Muse side chat (`chat.stream` in draft mode or `session.start`) and persists `(channel_id, thread_ts) <-> returned session_id`.
- **Side chat created outside Slack (on `muse.ai` or Beeper):** when `sessions.list` or a subscribed event reveals an unmapped `is_thread: true` session, the adapter posts a root message in the App DM (`*Side chat:* <title>`) and records its `ts` as `thread_ts`, mirroring subsequent messages into that thread.

---

## 3. Inbound & Streaming Reply Flow

```text
Slack User sends message
   │
   ├─► 1. Look up (slack_user_id) -> Muse Core session; if VM asleep:
   │      post placeholder "_Waking your Muse…_" (or assistant.threads.setStatus)
   │      and run: auth/check -> SSR vmId -> /api/hatch/vm/wake -> /api/hatch/token -> Noise XX
   │
   ├─► 2. Send chat.stream over Noise (service: daemon):
   │      { items: [{type: "text", text}], node_id: "<adapter_device_uuid>",
   │        session_id?: "<uuid>", capabilities: ["chat_cancel", "delta_stream"] }
   │      Record accepted message_id for cross-client echo suppression.
   │
   ├─► 3. Receive NDJSON events on chat.subscribe / chat.stream:
   │      - delta.message_start -> post/reuse placeholder message with [Stop] button
   │      - delta.text_append   -> append to in-memory buffer; flush via chat.update
   │                               at most once every 1000 ms (respects Slack Tier 3 limits)
   │      - delta.tool_start    -> update footer context block ("Working…")
   │      - delta.message_done  -> final chat.update removing [Stop] button
   │      - message.assistant   -> reconcile canonical text if different from delta buffer
   │
   └─► 4. If user clicks [Stop] button:
          block_actions -> chat.cancel { session_id? } -> mark message "_Stopped._"
```

### Slack-Specific Edge Cases

- **Message length (4,000 chars for `chat.update` / 3,000 chars per Block Kit `section`):** if a Muse reply exceeds ~3,500 chars, finalize the current Slack message and spill the remainder into a follow-up message in the same thread.
- **Markdown conversion:** Muse emits standard Markdown; convert `**bold**` → `*bold*`, `[label](url)` → `<url|label>`, and preserve fenced code blocks before calling `chat.update`.
- **Cross-client echo:** if `message.user` arrives with a `message_id` not sent by this Slack adapter (i.e. sent from `muse.ai` or Beeper), post it into the mapped thread prefixed with `_Sent from Muse:_` so the Slack thread stays in sync.

---

## 4. Approvals (HITL) via Slack Block Kit

When `sentinel` has a pending approval (discovered via `egress.approvals` / `egress.approval`), the adapter posts an interactive Block Kit message in the relevant DM/thread:

```json
{
  "blocks": [
    {
      "type": "header",
      "text": { "type": "plain_text", "text": "Muse approval requested" }
    },
    {
      "type": "section",
      "text": {
        "type": "mrkdwn",
        "text": "*<cardTitle>*\n<summary of action / destination / connector>"
      }
    },
    {
      "type": "actions",
      "block_id": "muse_approval:<approval_id>",
      "elements": [
        {
          "type": "button",
          "style": "primary",
          "text": { "type": "plain_text", "text": "Allow once" },
          "action_id": "muse_approve",
          "value": "{\"approval_id\":\"<id>\",\"decision\":\"allow_once\"}"
        },
        {
          "type": "button",
          "text": { "type": "plain_text", "text": "Allow for task" },
          "action_id": "muse_approve",
          "value": "{\"approval_id\":\"<id>\",\"decision\":\"allow_session\"}"
        },
        {
          "type": "button",
          "text": { "type": "plain_text", "text": "Always allow" },
          "action_id": "muse_approve",
          "value": "{\"approval_id\":\"<id>\",\"decision\":\"allow_always\"}"
        },
        {
          "type": "button",
          "style": "danger",
          "text": { "type": "plain_text", "text": "Deny" },
          "action_id": "muse_approve",
          "value": "{\"approval_id\":\"<id>\",\"decision\":\"deny\"}"
        }
      ]
    }
  ]
}
```

- **Decision handling:** On `block_actions`, verify the clicking `slack_user_id` owns that Muse account, call `egress.approval.decide` (`service: sentinel`), and replace the `actions` block via `chat.update` with a `context` block (`"Allowed once by <@U...> at HH:MM"`).
- **Only render options present in `decisionOptions`** from `egress.approval` (and pass `allow_always_scope` / `credential_id` when required).

---

## 5. Onboarding, Commands & Credential Storage

### Slash Commands

| Command | Behavior |
| --- | --- |
| `/muse connect` | Opens a Slack Modal for the user's own Muse email → calls `POST /api/auth/native/send-otp` → transitions modal to 6-digit code input → `confirm-otp` → stores encrypted `hatch_*` cookies |
| `/muse new [title]` | Creates a new side-chat thread in the App DM and binds it to a fresh Muse session |
| `/muse list` | Runs `sessions.list` and returns an ephemeral list of active/pinned/archived side chats with jump links to their Slack threads |
| `/muse status` | Reports session validity, VM wake state, and Noise socket status |
| `/muse disconnect` | Closes the user's Muse WebSocket and wipes their encrypted cookies from the store |

### Minimal Relational Schema (SQLite for single-node / Postgres for multi-user)

```sql
users (
  slack_team_id     TEXT,
  slack_user_id     TEXT,
  muse_vm_id        TEXT,
  muse_vm_name      TEXT,
  muse_gateway_url  TEXT,
  enc_cookies_blob  BLOB,   -- AES-256-GCM encrypted JSON {hatch_sess, hatch_gw, hatch_vml, frl_access_token?}
  updated_at        INTEGER,
  PRIMARY KEY (slack_team_id, slack_user_id)
);

session_map (
  slack_team_id        TEXT,
  slack_user_id        TEXT,
  muse_session_id      TEXT,
  is_primary           BOOLEAN,
  slack_channel_id     TEXT,
  slack_thread_ts      TEXT,  -- NULL for primary top-level DM
  last_stream_seq      INTEGER DEFAULT 0,
  last_chat_event_seq  INTEGER DEFAULT 0,
  PRIMARY KEY (slack_team_id, slack_user_id, muse_session_id)
);

sent_messages (
  muse_message_id   TEXT PRIMARY KEY,
  slack_channel_id  TEXT,
  slack_ts          TEXT,
  origin            TEXT    -- 'slack' | 'muse'
);
```

### Required Slack App Scopes

- **Bot Token Scopes:** `chat:write`, `im:history`, `im:read`, `im:write`, `commands`, `users:read` (plus `assistant:write` if enabling Pattern B, and `files:read`/`files:write` for attachments).
- **Event Subscriptions:** `message.im` (plus `assistant_thread_started`, `assistant_thread_context_changed` for Pattern B).
- **Interactivity:** enabled (for Block Kit approval buttons, `[Stop]`, and `/muse connect` modals).

---

## 6. Security Gates & Implementation Roadmap

Before writing or deploying a Slack adapter:

1. **M0 — Pre-implementation verification (Gates):**
   - Implement AMD SEV-SNP `msg2` attestation verification (currently a documented known gap in `client/muse_noise.py`).
   - Run one authorized live write-path test against a user-owned Muse account to confirm exact `chat.stream`, `chat.subscribe`, `session.start`/`rename`/`archive`, and `egress.approval.decide` responses match the bundle-recovered schemas.
2. **M1 — Muse Core library (`muse_core/`):**
   - Extract `client/` into an async library with persistent connection pool, `chat.subscribe` NDJSON reader, `chat.stream` sender, `chat.cancel`, cursor persistence, and reconnect backoff.
3. **M2 — Slack Socket Mode MVP:**
   - Single-user local bot using `slack-bolt` (Python) in Socket Mode: App DM main chat, `/muse connect`, VM wake status, debounced streaming replies, `[Stop]` button.
4. **M3 — Side-Chat Parity & HITL Approvals:**
   - DM thread ↔ `session_id` mapping, `/muse new` & `/muse list`, cross-client echo mirroring, Block Kit approval cards → `egress.approval.decide`.
5. **M4 — Multi-User Hardening & Drift Monitoring:**
   - Envelope-encrypted credential store (KMS/AES-GCM), per-user isolation, scheduled `muse-beeper-update` runs to catch protocol changes early, optional Slack AI Assistant panel mode.
