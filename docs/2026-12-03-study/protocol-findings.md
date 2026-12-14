# Muse (Hatch) client protocol — reverse-engineering findings

Source: muse.ai post-login JavaScript bundle + captured traffic on a user-owned
account. All tokens/cookies/IDs redacted. Captured 2026-12-03.

## 1. Big picture

Muse's web client does NOT talk to a plain REST/JSON API for chat. After login it:

1. Authenticates on `muse.ai` (OTP → Meta FRL token → `hatch_*` session cookies).
2. Wakes the account's dedicated confidential VM: `POST muse.ai/api/hatch/vm/wake` `{vm_id,...}`.
3. Fetches a short-lived gateway credential: `POST muse.ai/api/hatch/token` `{vmAddress,vmName}` → `auth_token`
   (and `POST muse.ai/api/hatch/noise-notary-token` `{vmName}` → `notary_token`).
4. Opens ONE WebSocket to the VM:
   `wss://hatch.metaaivm.com/v1/noise?vm_id=<vm>&auth_token=<tok>&app_id=<const>&request_id=<uuid>[&notary_token=<tok>]`
5. Runs a **Noise_XX_25519_AESGCM_SHA256** handshake over that socket, and
   **verifies the server VM with AMD SEV-SNP remote attestation** (VCEK/ASK/ARK
   cert chain, chip_id + launch measurement, optional pinning) before trusting it.
6. Tunnels an **HTTP-like RPC** through the encrypted channel: each call is
   `{verb, path, headers, body}` with a numeric streamId, zstd-compressed, replies
   streamed back as body chunks / NDJSON records.

So "the connector" = a client that logs in on muse.ai, leases+wakes the VM, does the
Noise handshake with SEV-SNP attestation, then speaks this RPC. Beeper's `hatch_sess`
/ `frl_access_token` login options and its "wakes up your Muse" step map 1:1 to this.

## 2. Transport / framing

- WS endpoint: `wss://hatch.metaaivm.com/v1/noise` (per-account `vm_id`).
- Handshake: Noise pattern `Noise_XX_25519_AESGCM_SHA256`. X25519 via WebCrypto,
  libsodium fallback. 3-message XX handshake, then `split()` into send/recv keys.
- Attestation (confidential compute): platform `AMD_SEV_SNP`; verifies VCEK signed by
  ASK signed by ARK, checks `chip_id`, `reportedTcb`, launch `measurement`; supports
  pinning (`candidateChipIds`, `nonce`) and a notary token. This is the real barrier:
  the client won't trust a server that can't produce a valid SEV-SNP report.
- Inner codec: custom binary frames (magic + length-prefixed), NOT protobuf-es
  (no fileDesc/typeName present). Each request serialized as
  `{verb, path, headers[], body, endBody}` wrapped in `{streamId, kind:"request"|"bodyChunk"|"reset"}`.
- Services multiplexed on the one socket: `daemon`(0), `sentinel`(1), `vault`(2),
  `authd`(3), `ssh_access`(4), `yolk`(5). Chat is `daemon`; approvals/permissions are `sentinel`.
- Compression: **zstd** both directions (`Accept-Encoding: zstd`), gzip fallback.
- Close codes reveal the model: 4003 noise_handshake_failed, 4004 decrypt_error,
  4007 cvm_readiness_failed, 4008/4010 subscription_lost/ended, 4009 request_timeout.

## 3. RPC surface (verb path → meaning), `noiseOnly` = only over the Noise channel

### Chat (service: daemon)
| method | verb path | notes |
|---|---|---|
| chat.stream | POST /chat/stream | **send a message; reply streams back** (subscription) |
| chat.stream_events | POST /chat/stream-events | live events (subscription) |
| chat.subscribe | POST /chat/subscribe | subscribe to a conversation (subscription) |
| chat.history | GET /chat/history | backfill |
| chat.history_window | GET /chat/history-window | windowed backfill |
| chat.message_get | GET /chat/message | single message |
| chat.cancel | POST /chat/cancel | stop generation |
| chat.poke | POST /chat/poke | nudge |
| chat.mark_seen | POST /api/chat/{thread_id}/seen | read state |
| chat.unread_count | GET /chat/unread-count | |
| chat.delete_message / chat.delete_turn | POST /api/chat/delete-message / delete-turn | |
| chat.search | GET /chat/search | |
| chat.sxs.select | POST /api/chat/sxs/select | pick between side-by-side answers |
| chat.themes[.set] | /api/chat/themes[/set] | |

### Side chats = "sessions" (service: daemon)
A side chat is a **session** with a thread UUID (URL `muse.ai/thread/<uuid>`).
| method | verb path |
|---|---|
| sessions.list | GET /api/session/list |
| sessions.get | GET /api/session/list/{id} |
| session.start | POST /session/start   (create side chat) |
| session.rename | POST /session/rename |
| session.delete | POST /session/delete |
| session.archive / unarchive | POST /session/archive, /unarchive |
| session.pin / unpin | POST /session/pin, /unpin |
| (create in a space) | POST /api/spaces/{space_id}/side-chat |

### Approvals / HITL (service: sentinel)
| method | verb path |
|---|---|
| egress.approvals | GET /approvals |
| egress.approval | GET /approvals/{approval_id} |
| egress.approval.decide | POST /approvals/{approval_id}/decide |
| egress.approval.edit_message / editable_message | /approvals/{approval_id}/edit-message, /editable-message |
| egress.approval.history | GET /approvals/history |
| egress.permissions[.*] | GET/PATCH/DELETE /permissions[...] (connectors, hitl, mitm, scopes, tproxy, network-rules...) |

### Identity / agent / memory / onboarding
- identity: GET /identity ; identity.subscribe: POST /identity/subscribe (agent name+avatar, live)
- agent.status (availability — why it knows when Muse is down)
- memory.get/search/consolidate/reindex: POST /memory/*
- onboarding.*: /onboarding/* (the name-picker etc.)

### Shared agents (relevant: this is literally the "give another client access to my VM" path)
- shared_agents.remote.open (POST /api/shared-agents/remote/open, subscription)
- shared_agents.remote.send (POST /api/shared-agents/remote/send)
- Same WS, with a Shared-Agent gateway that only allows a `vm_id` query param.

## 4. Auth chain (matches Beeper's login flows)
1. `POST muse.ai/api/auth/native/send-otp {contact_point,region}`
2. `POST muse.ai/api/auth/native/confirm-otp {otp_code,remember_device,...}`
3. Client posts an `frl_access_token` to `auth.meta.com/hatch/session/bootstrap` → sets `hatch_*` cookies.
4. `hatch_sess` (session), `hatch_gw` (gateway), `hatch_vml` (VM lease) — Beeper stores these.
5. `frl_access_token` = Beeper's `renewable_session`; "renewable" = re-mint session from it.

## 5. Implications for downstream ports (example: Telegram)
Porting is a feature request built on this study, not its goal. Whatever the target transport,
capturing traffic is NOT enough and a MITM proxy won't work: content is Noise-encrypted
AND the server is attested with SEV-SNP. Any port must reimplement the client stack:

1. Login: OTP → FRL token → `hatch_*` cookies (or accept pasted `hatch_sess`).
2. `vm/wake` + `/api/hatch/token` to get `vm_id` + gateway `auth_token`.
3. Noise_XX_25519_AESGCM_SHA256 handshake over `wss://hatch.metaaivm.com/v1/noise`.
   Decide whether to verify SEV-SNP attestation (Beeper's connector must handle this too).
4. Custom frame codec + zstd + the HTTP-over-Noise RPC above.
5. Map onto the target transport — Telegram as the worked example:
   - main chat / each side chat (session) → one forum topic; key on thread UUID.
   - session.start/rename/delete/archive ↔ createForumTopic/editForumTopic/deleteForumTopic.
   - chat.stream ↔ send + stream reply into a message (edit) / draft.
   - egress.approval(.decide) ↔ inline buttons.
   - identity.subscribe ↔ topic/avatar name; agent.status ↔ availability banner.
   - chat.mark_seen one-way only (Telegram has no bot read receipts).

## Update: inner framing is protobuf (verified with a working client)

The HTTP-over-Noise envelope is protobuf (`proto/noise_envelope.proto`, `proto/noise_transport.proto`),
recovered from base64 `FileDescriptorProto`s embedded in the bundle:

- Each WebSocket binary message after the handshake = AES-GCM(ad = empty) of one
  `ingress_rev_proxy.NoiseTransportFrame {chunk_id, chunk_index, total_chunks, payload}`; payloads
  are chunked at 65489 bytes, at most 256 chunks.
- Client → VM: reassembled payload = `hatch.noise.ServiceRequest {service, payload = ServiceFrame}`.
- VM → client: `hatch.noise.ServiceResponse {payload = ServiceFrame}`.
- `ServiceFrame {stream_id, oneof kind {request, response, body_chunk, reset}}`;
  `ApplicationRequest {verb, path, headers[], body, end_body}`.
- Handshake payloads: msg1 = `{1: client_nonce (32 bytes)}`; msg2 = attestation blob, or an RV
  challenge `{1: attestation, 2: state, 3: vm_nonce, 4: vm_proof, 5: chip_binding}`; msg3 = empty
  unless an RV challenge requires the notary token plus recovery-key proof.
- Gateway token: `POST /api/hatch/token {vmAddress: gatewayUrl, vmName}` → `{token, notary_token}`.
  VM id/name/gatewayUrl come from the `muse.ai/` SSR payload.

See `docs/client-verification.md` for the live run of `client/list_sessions.py`.

## Update 2026-12-14: additive route drift

`muse-beeper-update` against the muse.ai bundle of 2026-12-14 found 457 routes (431 on 2026-12-03):
26 added, none removed or changed. Noise name, gateway path, cookie names, framing limits and
all 5 tracked descriptors are unchanged (recommendation `record`). The new routes are recovered from
the bundle only; none were called.

| method | verb path | service |
|---|---|---|
| appointments.details | GET /api/appointments/details | daemon |
| appointments.events | POST /api/appointments/events | daemon |
| appointments.results | GET /api/appointments/results | daemon |
| browser_task.takeover_attempt | POST /api/browser-task/{task_id}/takeover-attempt | daemon |
| connectors.webhook_registration | GET /connectors/{id}/webhooks/registration | daemon |
| experiences.availability | GET /api/experiences/availability | daemon |
| meetings.ask | POST /api/meetings/{chat_id}/ask | daemon |
| meetings.leave | POST /api/meetings/{chat_id}/leave | daemon |
| meetings.post | POST /api/meetings/{chat_id}/post | daemon |
| meetings.transcript | GET /api/meetings/{chat_id}/transcript | daemon |
| meetings.wrap_up | POST /api/meetings/{chat_id}/wrap_up | daemon |
| muse_games.cover | GET /api/game/platform/games/{name}/cover?token={token} | daemon |
| muse_games.host_link.poll | GET /api/game/platform/host?client={client}&token={token}&wait={wait} | daemon |
| muse_games.host_link.send | POST /api/game/platform/host?client={client}&token={token} | daemon |
| muse_games.host_status | GET /api/game/host/status | daemon |
| muse_games.invite_state | GET /api/game/invites/{share_id}/state | daemon |
| muse_games.playing | GET /api/games/{slug}/playing | daemon |
| peers.activity.ignore | POST /peers/activity/{activity_id}/ignore | daemon |
| peers.connections.share | POST /peers/connections/{connection_id}/share | daemon |
| sharing.seal | POST /api/sharing/seal | daemon |
| voice.mic_status | POST /api/voice/mic-status | daemon |
| wallet.default_shipping_address.get | GET /api/wallet/default_shipping_address | daemon |
| wallet.payment_verification.callback | POST /wallet/payment-verification/callback | daemon |
| wallet.payment_verification.start | POST /wallet/payment-verification/start | daemon |
| wallet.preference.get | GET /wallet/preference | daemon |
| wallet.preference.set | POST /wallet/preference | daemon |

Reading (inference): new product surface — meetings, appointments, wallet/payment verification,
games, peer sharing — none of which touches the transport or the chat/session routes a bridge uses.
