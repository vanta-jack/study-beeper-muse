# study-beeper-muse

Reverse-engineering study of how Beeper's `muse` bridge connects to Muse (muse.ai), with the goal
of porting the same connection to Telegram — one Telegram forum topic per Muse side chat.

The whole research pipeline lives here: the capture and analysis scripts, the protobuf schemas
recovered from Muse's web bundle, sanitized traces, the written findings, and a working
read-only Python client that speaks Muse's encrypted protocol.

## What was established

Beeper is not using a partner API. Its `muse` bridge holds an ordinary muse.ai web session
(`hatch_*` cookies or an `frl_access_token`) and speaks Muse's own client protocol: a
Noise-encrypted WebSocket to the account's dedicated Muse VM, carrying protobuf-framed
HTTP-like RPC. `client/` reimplements that path and was verified against a live account.

Full write-up: [`docs/2026-12-03-study/`](docs/2026-12-03-study/README.md).

## Layout

| Path | What |
| --- | --- |
| `docs/2026-12-03-study/` | Findings: protocol write-up, live-client verification, the 431-route RPC table |
| `client/` | The Python Muse client (see below) |
| `proto/` | Protobuf schemas recovered from the muse.ai bundle (`.proto` + raw `.desc`) |
| `scripts/capture/` | `cdplog.py` (Chrome CDP HTTP/WS logger), `dumpcookies.py` (exports the muse/meta cookies to a 0600 file) |
| `scripts/analysis/` | `fetch_js_chunks.sh`, `extract_protos.py`, `grep_rpc_routes.py`, `sanitize_trace.py`, `js-chunk-urls.txt` |
| `traces/2026-12-03-study/beeper/` | Beeper bridge login flows, provisioning responses, Desktop log excerpt |
| `traces/2026-12-03-study/muse/` | Sanitized muse.ai web session capture |
| `tests/` | Offline tests: Noise XX round-trip against a local responder, framing, payload codecs |

### `client/`

| File | Role |
| --- | --- |
| `muse_http.py` | Cookie session → VM discovery → `vm/wake` → gateway token |
| `noise.py` | `Noise_XX_25519_AESGCM_SHA256` initiator |
| `envelope.py` | `NoiseTransportFrame` chunking + `ServiceRequest`/`ServiceFrame` encoding |
| `handshake_payloads.py` | Handshake payload codecs (client nonce, msg2 RV challenge) |
| `muse_noise.py` | WebSocket transport and HTTP-over-Noise requests |
| `list_sessions.py` | CLI: lists the main chat and side chats (GET only) |

## Running it

```bash
pip install -r requirements.txt
python -m unittest discover tests

# Export cookies from a signed-in Chrome (CDP on :29229), then:
python scripts/capture/dumpcookies.py
python client/list_sessions.py --cookies ~/capture/secrets/cookies.json
```

```
auth/check: {'status': 200, 'ok': True, 'outcome': 'validated'}
vm/wake: (200, 'wake_requested')
noise: msg3 sent, transport keys split
GET /api/session/list -> 200 (application/json, 797B)
2 session(s)
  - [side chat] 'Three trip ideas' id=… unread=0
  - [main] 'Explore AI assistant capabilities' id=… unread=0
```

## Re-running the research pipeline

1. Sign in to muse.ai in Chrome (CDP on `:29229`) and run `scripts/capture/cdplog.py` to record traffic.
2. `scripts/capture/dumpcookies.py` → `~/capture/secrets/cookies.json` (never committed).
3. `scripts/analysis/fetch_js_chunks.sh scripts/analysis/js-chunk-urls.txt js-chunks/`, then
   `extract_protos.py js-chunks proto` and `grep_rpc_routes.py js-chunks > docs/2026-12-03-study/rpc-routes.jsonl`.
4. `sanitize_trace.py raw.jsonl traces/2026-12-03-study/muse/<name>.sanitized.jsonl` before committing any capture.

## Ground rules

- `client/list_sessions.py` issues GET requests only; nothing in this repo mutates a Muse account.
- Secrets — `hatch_*` cookies, gateway/notary tokens, `frl_access_token`, raw captures — are
  gitignored and must never be committed. Run `sanitize_trace.py` on every capture first.
- Keep reported, implemented and verified behavior separate; `docs/2026-12-03-study/client-verification.md`
  records exactly what has been observed live.
