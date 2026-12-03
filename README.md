# study-beeper-muse

Reverse-engineering study of how Beeper's `muse` bridge talks to Muse (muse.ai), aimed at a
Telegram port where each Muse side chat becomes a Telegram forum topic. Everything used in the
study lives here: capture tools, analysis scripts, recovered protobuf schemas, sanitized traces,
docs, and a working read-only Python client.

## Layout

| Path | What |
| --- | --- |
| `client/` | Python Muse client: `muse_http.py` (cookies → VM → wake → gateway token), `noise.py` (Noise XX), `envelope.py` (protobuf framing), `muse_noise.py` (WebSocket + HTTP-over-Noise), `list_sessions.py` (CLI) |
| `proto/` | Protobuf schemas recovered from the muse.ai bundle (`.proto` + raw `.desc`) |
| `tools/capture/` | `cdplog.py` (Chrome CDP HTTP/WS logger), `dumpcookies.py` (exports muse/meta cookies to a 0600 file) |
| `tools/analysis/` | `fetch_js_chunks.sh`, `extract_protos.py`, `grep_rpc_routes.py`, `sanitize_trace.py`, `js-chunk-urls.txt` |
| `traces/beeper/` | Beeper bridge login flows, provisioning responses, Desktop log excerpt |
| `traces/muse/` | Sanitized muse.ai web session capture and client run logs |
| `docs/` | `protocol-findings.md`, `client-verification.md`, `rpc-routes.jsonl` (431 RPC routes) |
| `tests/` | Offline tests (Noise round-trip vs. local responder, framing, payload codecs) |

## Pipeline

1. Log in to muse.ai in Chrome (CDP on `:29229`), run `tools/capture/cdplog.py` to record traffic.
2. `tools/capture/dumpcookies.py` → `~/capture/secrets/cookies.json` (never committed).
3. `tools/analysis/fetch_js_chunks.sh tools/analysis/js-chunk-urls.txt js-chunks/` then
   `extract_protos.py js-chunks proto` and `grep_rpc_routes.py js-chunks > docs/rpc-routes.jsonl`.
4. `sanitize_trace.py raw.jsonl traces/muse/<name>.sanitized.jsonl` before committing any capture.
5. `python client/list_sessions.py --cookies ~/capture/secrets/cookies.json`

```
pip install -r requirements.txt
python -m unittest discover tests
python client/list_sessions.py --cookies ~/capture/secrets/cookies.json
```

`list_sessions.py` only issues GET requests. Secrets (`hatch_*` cookies, gateway/notary tokens,
raw captures) are gitignored and must stay out of the repo.
