# Client verification

## Verified live (2026-12-03, user-owned test account)

`python client/list_sessions.py` completed every stage against production:

| Stage | Result |
| --- | --- |
| `POST /api/auth/check` with exported `hatch_*` cookies | 200, `outcome: validated` |
| VM discovery from `muse.ai/` SSR payload (`vms[0].vmId/vmName/gatewayUrl`) | found |
| `POST /api/hatch/vm/wake` | 200, `wake_requested` |
| `POST /api/hatch/token {vmAddress, vmName}` | 200, `token` (935 B) + `notary_token` (575 B) |
| `wss://hatch.metaaivm.com/v1/noise?vm_id&auth_token&notary_token&app_id=hatch-web&app_version=2&request_id` | open |
| Noise XX msg1 (payload `{1: client_nonce[32]}`) → msg2 (166 B, 70 B payload) → msg3 (empty payload) → split | ok |
| `GET /api/session/list` over Noise (service `daemon`) | 200 JSON, 2 sessions (1 main, 1 side chat) |

Response shape: `{"ok": true, "result": {"sessions": [{session_id, title, snippet, is_primary,
is_thread, archived, pinned, status, unread_count, can_send_messages, can_send_actions,
created_at_ms, updated_at_ms}]}}`. The side chat's `session_id` equals the `muse.ai/thread/<uuid>` id.

Notes:
- Browser-like headers (`sec-fetch-*`, `sec-ch-ua`, Chrome UA) are required; `POST /api/auth/check`
  returns 403 without them.
- The VM presented a "standard" msg2 payload (no RV challenge), so msg3 carries no credentials.
- The client does **not** verify the SEV-SNP attestation in msg2. The web client does.

## Re-verified live (2026-12-14, second user-owned test account)

`muse-beeper-verify` passed every stage against production on a different Muse account, with no
code changes: auth check 200 `validated`, VM wake `wake_requested`, gateway token + notary token,
Noise XX msg1/msg2/msg3/split with a standard msg2 (no RV challenge), and `GET /api/session/list`
200 with 1 session (1 main, 0 side chats — a new account). The optional `beeper.login_flows` stage
also passed: the bridge still offers `cookies`, `email`, `native_session`, `renewable_session`.
Sanitized capture: `traces/2026-12-03-study/muse/muse-web-session-2026-12-14.sanitized.jsonl`;
run reports: `traces/2026-12-03-study/runs/2026-12-14/`.

## Not implemented / not verified

- RV challenge path (msg2 field 2 = unprovisioned/provisioned): needs the notary token and the
  account recovery key to build the msg3 VM/client proof.
- Streaming routes (`chat.stream`, `chat.subscribe`), sending messages, side-chat mutation.
- Request bodies are sent uncompressed; responses with `content-encoding: zstd` are decompressed.
