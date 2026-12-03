---
name: muse-beeper-update
description: Re-discover how Beeper's muse bridge and the muse.ai client talk to Muse, diff the result against the documented baseline (RPC routes, protobuf descriptors, Noise/gateway/endpoint invariants, Beeper login flows), investigate any drift, and refresh the baseline, client and muse-beeper-verify workflow to match. Use when muse-beeper-verify fails, when Muse or Beeper ships an update, or when asked to check for new or unforeseen protocol changes. Not for routine smoke tests; use muse-beeper-verify for those.
license: Apache-2.0
compatibility: Requires Python 3.10+, requirements.txt (incl. playwright), a Chrome with remote debugging signed in to muse.ai, and network access to muse.ai and matrix.beeper.com. Needs judgment; meant for an agent with a VM.
metadata:
  repository: vanta-jack/study-beeper-muse
  baseline: docs/2026-12-03-study/protocol-baseline.json
  pairs-with: muse-beeper-verify
---

# muse-beeper-update

`muse-beeper-verify` assumes the protocol is unchanged. This skill finds out whether that is
still true and, when it is not, re-derives the protocol and updates the verify workflow so it
tests the new one. It has a mechanical part (a drift report) and an investigative part (you).

Read-only toward the accounts: no messages, no side-chat changes, no approvals. Work files go in
`.drift/` (gitignored). Secrets never go in git, `.env`, reports or docs.

## Inputs

From the repo-root `.env` (copy `.env.example`): `MUSE_EMAIL`, `BEEPER_EMAIL`, `CHROME_CDP`,
`MUSE_COOKIES`, `BEEPER_TOKEN_FILE`. Sign-in OTPs go to those mailboxes; ask the human to relay
them. Use only accounts the human owns or controls.

## 1. Produce the drift report

1. Sign in to muse.ai as `MUSE_EMAIL` in the Chrome at `CHROME_CDP` and open a chat so the
   post-login bundle loads. Optionally start `scripts/capture/cdplog.py <cdp> .drift/raw.jsonl`
   **before** signing in to record the HTTP side.
2. Optional, for the Beeper check: `python scripts/capture/beeper_token.py` while Beeper Desktop is
   signed in as `BEEPER_EMAIL`.
3. Run:
   ```bash
   python .agents/skills/muse-beeper-update/scripts/discover.py --report .drift/report.json
   ```
   Use `--chunks DIR` to analyse an already-downloaded bundle. Exit code: `0` no drift,
   `1` drift found, `2` nothing could be checked.

What it compares (fresh output lands in `.drift/`):

| Check | Fresh source | Compared with |
| --- | --- | --- |
| `chunks` | JS chunks loaded by the muse.ai tab | `scripts/analysis/js-chunk-urls.txt` (new hashes alone are not drift) |
| `routes` | `grep_rpc_routes.py` on the bundle | `docs/2026-12-03-study/rpc-routes.jsonl` and the baseline routes |
| `protos` | `extract_protos.py` on the bundle | `proto/*.proto.desc` (byte-for-byte) |
| `probes` | Strings in the bundle | Baseline Noise name, HTTP endpoints, cookie name, gateway path, app id, chunk size |
| `beeper` | Bridge `login/flows` | Baseline login flow ids |

## 2. Investigate (judgment required)

The script only sees what it was written to look for. For every drift item, and for anything odd
even without drift:

- **Changed descriptor** — `diff` the regenerated `.proto` against `proto/`. Decide whether the
  change touches fields the client sends or parses (`NoiseTransportFrame`, `ServiceRequest`,
  `ServiceFrame`, `ApplicationRequest`) or is additive.
- **Changed or removed baseline route** — find the new call site in the bundle; confirm method,
  path and `service`.
- **Missing probe string** — locate where the value moved (renamed endpoint, new gateway host,
  different Noise pattern). A missing Noise name or a new handshake pattern means `client/noise.py`
  and `client/handshake_payloads.py` need rework.
- **Route regex or descriptor extraction finds nothing** — the bundler output changed; fix
  `scripts/analysis/` first, then rerun.
- **Beeper flow added/removed** — fetch that flow's steps the same way as
  `traces/2026-12-03-study/beeper/bridge-flows.json` and record them.
- **Unforeseen changes** the script cannot see: run `muse-beeper-verify` live, and compare a fresh
  `cdplog.py` capture (after `sanitize_trace.py`) with `traces/2026-12-03-study/muse/` for new
  endpoints, cookies, query parameters or handshake payload shapes (e.g. msg2 `rv_challenge`).

## 3. Update the workflow

When the drift is real and understood:

1. Update the client (`client/`) and `proto/` (regenerate with `extract_protos.py` into `proto/`).
2. Update `docs/2026-12-03-study/protocol-baseline.json` and `rpc-routes.jsonl`, and set `captured`
   to today's date. If the study moves on, start a new dated folder (`docs/YYYY-MM-DD-study/`,
   `traces/YYYY-MM-DD-study/`) rather than rewriting history, and point the skills at it.
3. Update `muse-beeper-verify` (its stages and `SKILL.md`) so it tests the new workflow.
4. Add or adjust offline tests in `tests/` for any new framing or handshake logic.
5. Run `python -m unittest discover tests`, then `muse-beeper-verify` live. Only call the update
   done when verify passes against production.
6. Write what changed in `docs/<study>/protocol-findings.md`, keeping reported, implemented and
   verified behavior separate.

If drift cannot be resolved (e.g. a new attestation or proof step the client cannot satisfy),
stop and report the stage, the evidence and what is needed; do not weaken checks to make verify pass.
