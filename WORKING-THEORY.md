---
last-update: 2026-12-14
commit: 9071c47
---

# Working theory — how Beeper connects to Muse

> [!Warning]
> This working theory is a snapshot. NEVER treat the document as a source of final truth, but a truth with expiration date relative to its last updated date.

> [!tip]
> Treat this document as something that would need to be updated as newer runs are executed in the future.

## The claim in one paragraph

Beeper's `muse` bridge is **an unofficial client of Muse's own web stack**, not a partner
integration. Beeper Cloud obtains the same `hatch_*` session credentials a browser gets from
`muse.ai`, then reimplements the muse.ai client: it wakes the account's dedicated Muse VM, mints a
short-lived gateway token, opens a Noise-encrypted WebSocket straight to that VM, and speaks an
HTTP-over-Noise protobuf RPC over it. Every chat operation — main chat, side chats, streaming,
approvals — is a request inside that encrypted tunnel. There is no REST API and no server-to-server
channel between Beeper and Meta.

## Why an unofficial client rather than a sanctioned integration

| Evidence | Status | Reading |
| --- | --- | --- |
| The bridge offers `cookies` and `native_session` login flows that take `hatch_sess`/`hatch_gw`/`hatch_vml` pasted out of a browser | verified (bridge `login/flows`) | No sanctioned integration accepts browser cookies; it holds a user session |
| `renewable_session` takes an `frl_access_token` (+ optional `frl_account_id`) | verified (bridge `login/flows`) | It re-mints sessions from a Meta account token, the way the web client does |
| The `email` flow is Muse's own OTP (`send-otp` → `confirm-otp`), after which the page bootstraps `hatch_*` cookies | verified (live capture) | Beeper replays Muse's sign-in server-side and keeps the result |
| One Muse account served two Beeper accounts at once, neither bumping the other | reported by the user | Ordinary multi-session auth, not an exclusive device link |
| Nothing new appeared in Muse's Devices list | reported by the user | That list tracks registered devices, not sessions; Beeper never registers |
| Beeper's own warning that "changes on Muse's side may interrupt the connection" | reported (UI) | Consistent with tracking an undocumented surface |
| The `muse` bridge is a normal Beeper Cloud bridge (`@musebot:beeper.local`) | verified (bridge provisioning) | Runs on Beeper's servers, not on the user's device |

Ruled out: a logged-in browser being driven, a companion/linked-device pairing (no pairing step,
no Devices entry), anything running on the user's phone, a route through the WhatsApp Muse bot,
and a single shared connection per Muse account.

**Not ruled out:** that Meta tolerates or privately sanctions this. The evidence shows the shape of
the client, not the business relationship.

## The connection, stage by stage

```
OTP / pasted cookies / frl_access_token
   └─► hatch_sess (+ hatch_gw, hatch_vml)            ── the whole trust anchor
        ├─ POST /api/auth/check                       (403 without browser sec-fetch/sec-ch-ua headers)
        ├─ GET muse.ai/ (SSR)  → vms[0].{vmId, vmName, gatewayUrl}
        ├─ POST /api/hatch/vm/wake {vmId}             → the account's VM is not always running
        └─ POST /api/hatch/token {vmAddress, vmName}  → {token, notary_token}
             └─► wss://hatch.metaaivm.com/v1/noise?vm_id&auth_token&notary_token
                                                      &app_id=hatch-web&app_version=2&request_id
                  Noise_XX_25519_AESGCM_SHA256  msg1{1: client_nonce[32]} → msg2 → msg3(empty) → split
                  AES-GCM(ad="") of NoiseTransportFrame{chunk_id, chunk_index, total_chunks, payload}
                    ServiceRequest{service=DAEMON, ServiceFrame{stream_id,
                      ApplicationRequest{verb, path, headers, body, end_body}}}
                  ◄ ServiceResponse{ServiceFrame{response | body_chunk | reset}}   (zstd-encoded)
```

The load-bearing idea: **the gateway is a transport, not an API.** `hatch.metaaivm.com` moves
ciphertext to one VM. The actual API — 457 recovered routes (431 on 2026-12-03), `/chat/stream`, `/session/start`,
`/approvals` — lives *inside* the Noise channel and is addressed like HTTP. That is why a proxy or
packet capture yields nothing, and why any reimplementation has to rebuild the whole stack rather
than call endpoints.

Corollaries worth holding onto:

- **The VM is the account.** Every session (main chat and each side chat) is state on one
  per-account VM that must be woken first. Beeper's "waking up your Muse" step is this.
- **Side chats are threads, keyed by UUID** (`muse.ai/thread/<uuid>`, `is_thread` in
  `/api/session/list`). That UUID is the stable key any bridge maps its own conversations onto.
- **Beeper can tell when Muse is unavailable** because `auth/check` and VM wake fail distinctly
  before any chat traffic. The test account reached HTTP 500 "Couldn't connect to Muse" *after* the
  OTP was accepted: sign-in and VM reachability are separate stages.

## Confidence

| Claim | Confidence | Basis |
| --- | --- | --- |
| Beeper holds muse.ai web session credentials | high | Bridge login flows name the exact cookies |
| The full HTTP → wake → token → Noise → protobuf chain is the real transport | high | Our own client runs it live and reads `/api/session/list`; unchanged across 2026-12-03 and 2026-12-14 on two accounts |
| Beeper's connector reimplements that same chain | medium | Inference: it is the only path those credentials open; Beeper's server traffic is not observable |
| The route table and message schemas are complete | medium | Recovered from the shipped bundle, only `session.list` exercised live; the table grew by 26 routes in 11 days, so treat it as a moving snapshot |
| Beeper verifies SEV-SNP attestation | unknown | The web client does; our client does not; Beeper's behavior is unobservable |

## What would falsify this

- A Beeper login flow or endpoint that takes something other than a Muse user credential.
- Muse traffic from Beeper that does not terminate at a per-account VM.
- A plain REST or GraphQL path that carries chat content outside the Noise channel.
- Any of the baseline invariants in `docs/2026-12-03-study/protocol-baseline.json` changing —
  which is exactly what `muse-beeper-update` is there to detect.

## Known gaps in this theory

- **SEV-SNP attestation is not verified** by our client, so a substituted responder would not be
  caught. The web client checks it; whether Beeper does is unknown.
- **The RV-challenge handshake** (msg2 field 2 = unprovisioned) is unimplemented; every observed
  run took the standard path.
- **Send and streaming are unexercised.** `/chat/stream` and the session mutations are recovered
  from the bundle, not run.
- **Token renewal** from `frl_access_token` is described by the login flow, not observed.
- The conclusions rest on two Muse accounts, one Beeper account pair, and two capture days
  (2026-12-03, 2026-12-14). The 2026-12-14 run found only additive route drift.

## Keeping this honest

Run `muse-beeper-verify` to confirm the chain above still works; run `muse-beeper-update` to detect
that the protocol moved. When either changes the picture, update this file, bump `last-update` and
`commit` in the frontmatter, and say which claim changed and on what evidence. Details and the raw
findings live in `docs/2026-12-03-study/`.
