# Study — 2026-12-03

Architectural exploration and reverse engineering of how Beeper's `muse` bridge connects to Muse:
the client type, authentication, VM wake, encrypted transport and RPC framing. Downstream uses —
for example a Telegram bridge — are feature requests that consume these findings; the closing
section of `protocol-findings.md` sketches what any such port would have to reimplement.

| Document | Contents |
| --- | --- |
| [`protocol-findings.md`](protocol-findings.md) | The protocol: authentication, VM wake, Noise handshake, attestation, protobuf RPC framing, route tables, and what any port (e.g. Telegram) would need |
| [`client-verification.md`](client-verification.md) | What `client/list_sessions.py` actually did against a live account, stage by stage, and what is still unimplemented |
| [`protocol-baseline.json`](protocol-baseline.json) | Machine-readable invariants the client depends on; asserted by `muse-beeper-verify`, diffed by `muse-beeper-update` |
| [`rpc-routes.jsonl`](rpc-routes.jsonl) | 457 HTTP-over-Noise routes extracted from the web bundle (431 on 2026-12-03, 26 added by 2026-12-14) (`method`, `httpMethod`, `path`, `service`, `streamMode`) |
| [`universal-spec.md`](universal-spec.md) | Transport-agnostic Muse bridge specification & schematic (auth, Noise/NDJSON wire protocol, core RPC & event contract, channel adapter interface) |
| [`slack-port-schematic.md`](slack-port-schematic.md) | Concrete Slack adapter schematic built on `universal-spec.md` (DM/thread side-chat mapping, debounced streaming, Block Kit HITL approvals, onboarding & storage) |

## Summary of findings

- **Connection type.** Beeper Cloud runs a bridge named `muse` that acts as an unofficial muse.ai
  client. Its provisioning API offers four login flows — email+OTP, browser cookie grab,
  pasted `hatch_sess`/`hatch_gw`/`hatch_vml` cookies, and a renewable `frl_access_token`. No
  partner API or OAuth app is involved; a sanctioned integration would not accept pasted cookies.
- **Why it never appears under Devices.** It holds a web session, not a registered device.
  Several Beeper accounts can hold sessions on one Muse account simultaneously.
- **Transport.** Messages do not travel over a readable REST API. The client wakes the account's
  dedicated Muse VM, fetches a short-lived gateway token, and opens one
  `wss://hatch.metaaivm.com/v1/noise` socket secured with `Noise_XX_25519_AESGCM_SHA256`.
- **Framing.** Inside the encrypted channel, requests are protobuf: `NoiseTransportFrame` chunks
  carrying `ServiceRequest` → `ServiceFrame` → `ApplicationRequest{verb, path, headers, body}`,
  multiplexed over six services (`daemon`, `sentinel`, `vault`, `authd`, `ssh_access`, `yolk`),
  with zstd-compressed responses.
- **Side chats are sessions.** `GET /api/session/list` returns the main chat (`is_primary`) and
  each side chat (`is_thread`), keyed by the same UUID as `muse.ai/thread/<uuid>` — the natural
  key for mapping Muse sessions onto any other chat transport (e.g. one Telegram topic each).
- **Verified.** A from-scratch Python client completes the whole path and reads the session list;
  it does not verify the SEV-SNP attestation that the web client checks.
