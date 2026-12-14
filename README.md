# study-beeper-muse

An architectural exploration and reverse-engineering study of how Beeper's `muse` bridge connects
to Muse (muse.ai): what kind of client it is, how it authenticates, how it reaches the account's
Muse VM, and what wire protocol it speaks.

The deliverable is understanding — a documented, reproducible picture of the connection plus a
working client that proves it. Porting the connection to other transports (for example a Telegram
bridge with one forum topic per Muse side chat) is a downstream feature request that builds on
these findings, not the goal of the study.

The whole research pipeline lives here: the capture and analysis scripts, the protobuf schemas
recovered from Muse's web bundle, sanitized traces, the written findings, a working read-only
Python client that speaks Muse's encrypted protocol, and agent skills that re-verify and
re-discover the protocol over time.

## What was established

Beeper is not using a partner API. Its `muse` bridge holds an ordinary muse.ai web session
(`hatch_*` cookies or an `frl_access_token`) and speaks Muse's own client protocol: a
Noise-encrypted WebSocket to the account's dedicated Muse VM, carrying protobuf-framed
HTTP-like RPC. `client/` reimplements that path and was verified against a live account.

Full write-up: [`docs/2026-12-03-study/`](docs/2026-12-03-study/README.md).

## Layout

| Path | What |
| --- | --- |
| [`WORKING-THEORY.md`](WORKING-THEORY.md) | Current working theory of the connection: claim, evidence, confidence, falsifiers (dated snapshot) |
| `docs/2026-12-03-study/` | Findings: protocol write-up, live-client verification, the 457-route RPC table, and universal bridge spec |
| [`docs/evals/`](docs/evals/README.md) | Dated blind agent benchmarks (methodology, 100-point rubric, and per-agent scorecards) |
| `client/` | The Python Muse client (see below) |
| `proto/` | Protobuf schemas recovered from the muse.ai bundle (`.proto` + raw `.desc`) |
| `scripts/capture/` | `cdplog.py` (Chrome CDP HTTP/WS logger), `dumpcookies.py` (exports the muse/meta cookies to a 0600 file), `beeper_token.py` (copies the Beeper Desktop Matrix token for read-only bridge checks) |
| `scripts/env_config.py` | Loads the repo-root `.env` for scripts and skills |
| `scripts/setup/bootstrap_vm.sh`, `scripts/doctor.py` | Prepare a fresh VM (deps, CDP Chrome, Beeper Desktop) and list remaining agent/human actions |
| [`AGENTS.md`](AGENTS.md) | Vendor-neutral entry point: which skill when, VM setup, human-in-the-loop steps |
| `scripts/analysis/` | `fetch_js_chunks.sh`, `extract_protos.py`, `grep_rpc_routes.py`, `sanitize_trace.py`, `js-chunk-urls.txt` |
| `traces/2026-12-03-study/beeper/` | Beeper bridge login flows, provisioning responses, Desktop log excerpt |
| `traces/2026-12-03-study/muse/` | Sanitized muse.ai web session captures (2026-12-03, 2026-12-14 re-verification) |
| `traces/2026-12-03-study/runs/` | Redacted `muse-beeper-verify` and `muse-beeper-update` reports, one folder per run date |
| `tests/` | Offline tests: Noise XX round-trip against a local responder, framing, payload codecs, skill format and drift detection |
| `.agents/skills/` | Agent skills (Agent Skills format, vendor-agnostic) for re-verifying and re-discovering the protocol |
| `.env.example` | Account reference for every run: `MUSE_EMAIL`, `BEEPER_EMAIL`, plus local secret paths |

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
python scripts/capture/dumpcookies.py        # writes $MUSE_COOKIES (default ~/capture/secrets/cookies.json)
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

## Agent skills

The canonical, vendor-agnostic playbooks live under `.agents/skills/` in the open
[Agent Skills](https://agentskills.io/specification) format (`SKILL.md` + `scripts/`, with
`agents/openai.yaml` UI metadata). Any agent with a VM can run them. Optional vendor-native layers
(currently `.devin/skills/`) are initialized from `.agents/skills/` when vendor-specific tools give
more consistent outcomes, and proven improvements are upstreamed back to `.agents/skills/` after
human greenlight.

| Skill | Question it answers | Entry point |
| --- | --- | --- |
| `muse-beeper-verify` | Does the documented workflow still work, assuming the protocol is unchanged? Pass/fail per stage: cookies → auth → VM wake → gateway token → Noise handshake → framing → session list, plus Beeper's bridge login flows | `scripts/verify.py` |
| `muse-beeper-update` | Did Muse or Beeper change? Re-derives routes, protobuf descriptors and protocol invariants from a fresh bundle, diffs them against `docs/2026-12-03-study/protocol-baseline.json`, and guides updating the client and the verify workflow | `scripts/discover.py` |
| `updating-skills` | Principles and playbook for updating `.agents/skills/` and `.<vendor>/skills/`, upstreaming proven changes after greenlight, and maintaining the `AGENTS.md` Skill Registry | `SKILL.md` |
| `vendor-porting-guide` | How should a vendor stay on `.agents/skills/` vs. initialize `.<vendor>/skills/`? | `SKILL.md` |

On a fresh VM, start with `bash scripts/setup/bootstrap_vm.sh` and `python scripts/doctor.py`;
[`AGENTS.md`](AGENTS.md) lists what an agent can do alone and what needs the human (OTPs, sign-ins).
`muse-beeper-update` grades drift as `additive`, `breaking` or `model` and recommends patching or
rebuilding from a fresh capture, so a protocol change produces a new study rather than layers of shims.
Either path waits for explicit human confirmation after discovery.

Both read accounts and paths from a repo-root `.env` (copy `.env.example`; emails and paths only, never secrets).

```bash
cp .env.example .env   # set MUSE_EMAIL and BEEPER_EMAIL
python .agents/skills/muse-beeper-verify/scripts/verify.py          # exit 0 = workflow intact
python .agents/skills/muse-beeper-update/scripts/discover.py        # exit 0 = no drift
```

## Agent benchmarks

Blind single-sentence drift-update evaluations against the `2026-12-03` baseline (full methodology,
rubric, and per-run details in [`docs/evals/`](docs/evals/README.md)):

| Date | Agent / Model | Active Time | Score | Details |
| --- | --- | --- | --- | --- |
| 2026-12-14 | Devin (`Normal → Fast`) | 101s | **98/100 (A+)** | [`2026-12-14-devin-fast.md`](docs/evals/2026-12-14-devin-fast.md) |
| 2026-12-14 | Antigravity (`Gemini 4 Hydrogen Low`, Run 1 pre-PR #3) | 49s | **62/100 (Incomplete)** | [`2026-12-14-antigravity-gemini-4-hydrogen-low-run1.md`](docs/evals/2026-12-14-antigravity-gemini-4-hydrogen-low-run1.md) |
| 2026-12-14 | Antigravity (`Gemini 4 Hydrogen Low`, Run 2 post-PR #3) | 115s | **92/100 (A-)** | [`2026-12-14-antigravity-gemini-4-hydrogen-low-run2.md`](docs/evals/2026-12-14-antigravity-gemini-4-hydrogen-low-run2.md) |

## Re-running the research pipeline

1. Sign in to muse.ai in Chrome (CDP on `:29229`) and run `scripts/capture/cdplog.py <cdp> <out> --reload` to record traffic (`--reload` reopens sockets that were already connected).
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
