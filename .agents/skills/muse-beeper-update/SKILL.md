---
name: muse-beeper-update
description: Re-discover how Beeper's muse bridge and the muse.ai client talk to Muse, diff the result against the documented baseline (RPC routes, protobuf descriptors, Noise/gateway/endpoint invariants, Beeper login flows), investigate any drift, propose a patch or a rebuild, and — only after explicit human confirmation — refresh the baseline, client and muse-beeper-verify workflow to match. Use when muse-beeper-verify fails, when Muse or Beeper ships an update, or when asked to check for new or unforeseen protocol changes. Not for routine smoke tests; use muse-beeper-verify for those.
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

0. `bash scripts/setup/bootstrap_vm.sh` on a fresh VM, then `python scripts/doctor.py` and resolve
   every line it prints (HUMAN lines need the person: OTPs and sign-ins).
1. Sign in to muse.ai as `MUSE_EMAIL` in the Chrome at `CHROME_CDP` and open a chat so the
   post-login bundle loads. (If switching away from a remembered Muse account shows "Your login
   session expired", reload muse.ai first.) Optionally start
   `scripts/capture/cdplog.py <cdp> .drift/raw.jsonl --reload` **before** signing in to record the
   HTTP side.
2. Optional, for the Beeper check: `python scripts/capture/beeper_token.py` while Beeper Desktop is
   signed in as `BEEPER_EMAIL`. If the saved token returns 401 even though Beeper Desktop shows
   "Connect Chat Accounts", log out and sign back in (human relays the Beeper code, plus the
   Beeper Recovery Key directly or via a secure prompt if asked — never in chat). Connecting a new
   Muse account inside Beeper triggers a second Muse 6-digit OTP and may require disconnecting an
   old Muse connection in Beeper Account Settings first (free tier allows one account per platform).
3. Run:
   ```bash
   python .agents/skills/muse-beeper-update/scripts/discover.py --report .drift/report.json
   ```
   Use `--chunks DIR` to analyse an already-downloaded bundle. Exit code: `0` no drift,
   `1` drift found, `2` nothing could be checked. Every drift item carries a `severity`
   (`additive`, `breaking`, `model`) and the report a `recommendation` (`none`, `record`,
   `patch`, `rebuild`) — see "Patch or rebuild" below.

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

## 3. Human confirmation gate (mandatory)

Discovery and investigation are read-only. **No change to the repo follows from them without
explicit confirmation from the human**, whether the plan is a patch, a rebuild, or just recording
additive drift in the baseline. Do not treat silence, an earlier approval, or the script's
`recommendation` as confirmation.

Stop and present:

1. The drift items with their severities and the script's `recommendation` (from `.drift/report.json`).
2. What you found investigating, separating observed evidence from inference.
3. Your proposed plan — `patch` or `rebuild` (see below) — with the files you would touch, and why
   if it differs from the script's recommendation.

Then wait. The human may confirm, choose the other path, narrow the scope, or stop. Proceed only
with what was confirmed; if new drift turns up while working, stop and confirm again.

## 4. Patch or rebuild

Decide what to propose before asking. The default pull is to patch what exists; resist it when the
assumptions underneath have moved, or the repo accumulates code written for a protocol that no
longer exists.

| Severity | Meaning | Examples |
| --- | --- | --- |
| `additive` | New surface; nothing the client uses changed | New routes, a new Beeper login flow |
| `breaking` | Something the client uses changed; the architecture still holds | A baseline route moved, a descriptor gained fields, an endpoint renamed |
| `model` | An assumption of the architecture is gone | Noise pattern changed, gateway path or session cookie gone, framing descriptors or the route table vanished |

`discover.py` recommends `rebuild` on any `model` item, or on `breaking` items in three or more
areas. Also choose **rebuild** yourself when any of these hold, whatever the script says:

- A falsifier listed in `WORKING-THEORY.md` has been met.
- The fix would need compatibility branches ("if old protocol … else …") in `client/`.
- `muse-beeper-verify` fails at a stage before `live.noise_handshake` for a protocol reason, not an expired session.
- You cannot explain the change from evidence (a fresh capture or the bundle), only work around it.

**Patch** (`record` / `patch`): change the affected code in place, adjust the baseline and tests,
and delete anything the change made obsolete. No dead paths or shims for the old behavior.

**Rebuild** (`rebuild`): treat the existing client as reference, not foundation.

1. Start `docs/YYYY-MM-DD-study/` and `traces/YYYY-MM-DD-study/`. Leave the old study untouched as history.
2. Re-derive from evidence outward: fresh `cdplog.py` capture → bundle analysis → new
   `protocol-baseline.json` → client → tests. Do not copy old modules forward unless the new
   evidence shows they still hold; copy deliberately, file by file, and say why.
3. Rewrite `WORKING-THEORY.md` from the new evidence, listing which old claims died.
4. Point both skills (`metadata.baseline`, scripts) at the new study, and remove client code the
   new protocol no longer needs.

## 5. Update the workflow

When the drift is real and understood, and the human has confirmed the plan:

1. Update the client (`client/`) and `proto/` (regenerate with `extract_protos.py` into `proto/`).
2. Update `docs/2026-12-03-study/protocol-baseline.json`, `rpc-routes.jsonl`, and
   `scripts/analysis/js-chunk-urls.txt`, and set `captured` to today's date. Save redacted
   verify/update reports under `traces/<study>/runs/<YYYY-MM-DD>/`. If the study moves on, start a
   new dated folder (`docs/YYYY-MM-DD-study/`, `traces/YYYY-MM-DD-study/`) rather than rewriting
   history, and point the skills at it.
3. Update `muse-beeper-verify` (its stages and `SKILL.md`) so it tests the new workflow. If any
   skill changed, update the Skill Registry table in `AGENTS.md`.
4. Add or adjust offline tests in `tests/` for any new framing or handshake logic.
5. Run `python -m unittest discover tests`, then `muse-beeper-verify` live. Only call the update
   done when verify passes against production.
6. Write what changed in `docs/<study>/protocol-findings.md` (and `universal-spec.md` if core RPC
   or event schemas moved), keeping reported, implemented and verified behavior separate.
7. Update `WORKING-THEORY.md` (claims, confidence, falsifiers) and bump its `last-update` and `commit`.

If drift cannot be resolved (e.g. a new attestation or proof step the client cannot satisfy),
stop and report the stage, the evidence and what is needed; do not weaken checks to make verify pass.
