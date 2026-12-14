---
name: muse-beeper-verify
description: Re-run the known Beeper/Muse connection workflow end to end and report pass/fail per stage (cookie session, VM wake, gateway token, Noise XX handshake, protobuf framing, read-only session list). Use when asked to verify, smoke-test or regression-test the Muse client in this repo, or to confirm the documented protocol still works before building on it. Assumes the protocol is unchanged; if a stage fails because the protocol moved, run muse-beeper-update instead.
license: Apache-2.0
compatibility: Requires Python 3.10+, the packages in requirements.txt, network access to muse.ai and hatch.metaaivm.com, and a muse.ai cookie export for live stages.
metadata:
  repository: vanta-jack/study-beeper-muse
  baseline: docs/2026-12-03-study/protocol-baseline.json
---

# muse-beeper-verify

Confirms that the connection path documented in `docs/2026-12-03-study/` still works. It is a
**workflow** check, not a diff against the last run: stages pass if the live service still behaves
the way the baseline describes, whatever the session contents happen to be.

Read-only. The only request sent over the encrypted channel is `GET /api/session/list`. Nothing is
sent, renamed, deleted or archived, and no cookie or token value is ever printed or written to a report.

## Inputs

Defaults come from the repo-root `.env` (copy `.env.example`). Never put secrets in it.

| Variable | Used for |
| --- | --- |
| `MUSE_EMAIL` | The Muse account the cookies belong to; recorded in the report, and the mailbox the OTP goes to if you must re-authenticate |
| `BEEPER_EMAIL` | The Beeper account whose `muse` bridge is checked |
| `MUSE_COOKIES` | Cookie export (default `~/capture/secrets/cookies.json`, mode 0600, gitignored) |
| `BEEPER_TOKEN_FILE` | Optional Beeper Matrix token for the bridge login-flow check |

## Steps

1. On a fresh VM: `bash scripts/setup/bootstrap_vm.sh`. Then `python scripts/doctor.py` and resolve
   what it lists; HUMAN lines (OTPs, sign-ins) need the person.
2. Make sure a cookie export exists and is fresh. If `live.cookies` or `live.auth_check` fails,
   sign in to muse.ai as `MUSE_EMAIL` in a Chrome with CDP on `CHROME_CDP` (the human relays the
   6-digit OTP; if switching away from a remembered account shows "Your login session expired",
   reload muse.ai first), then run `python scripts/capture/dumpcookies.py`.
   For the optional Beeper check: if `beeper_token.py` reports a 401 token even though Beeper
   Desktop shows "Connect Chat Accounts", log out of Beeper Desktop and sign back in as
   `BEEPER_EMAIL` (human relays the login code, and enters the Beeper Recovery Key directly or via
   a secure prompt if asked — never in chat), then re-run `beeper_token.py`.
3. Run the suite:
   ```bash
   python .agents/skills/muse-beeper-verify/scripts/verify.py --report .drift/verify.json
   ```
   Add `--offline` to run only the tests that need no account.
4. Read the per-stage output. Exit code: `0` all ran stages passed, `1` a stage failed, `2` setup
   problem (missing dependency or cookie export).

## Stages

| Stage | Passes when |
| --- | --- |
| `offline.unittests` | `tests/` passes (Noise XX round-trip, chunking/reassembly, request encoding, msg2 codec) |
| `offline.framing_constants` | `client/envelope.py` still matches the baseline chunk size and service ids |
| `offline.client_matches_baseline` | Client's gateway URL, app id/version and base URL match the baseline |
| `offline.noise_protocol` | Client implements `Noise_XX_25519_AESGCM_SHA256` |
| `live.cookies` | A cookie export exists and carries `hatch_sess` |
| `live.auth_check` | `POST /api/auth/check` returns 200 `validated` |
| `live.discover_vm` | The muse.ai SSR payload still exposes `vmId` / `vmName` / `gatewayUrl` |
| `live.vm_wake` | `POST /api/hatch/vm/wake` returns 200 |
| `live.gateway_token` | `POST /api/hatch/token` returns a gateway token |
| `live.noise_handshake` | msg1 → msg2 → msg3 → split completes on the gateway WebSocket (3 attempts; a just-woken VM may refuse the first) |
| `live.msg2_payload` | The VM sends a standard payload. An `rv_challenge` is **not drift** — it is the unimplemented provisioning path, so the run stops there |
| `live.session_list` | `GET /api/session/list` returns 200, exactly one `is_primary` session, and every baseline field |
| `beeper.login_flows` | Beeper's `muse` bridge still offers `email`, `cookies`, `native_session`, `renewable_session`. Skipped without a valid token |

## Interpreting failures

- **One live stage fails, earlier ones pass** — that is where the protocol or the account state
  changed. Report the stage, the status code and the body shape; do not guess at a fix.
- **`auth_check` 403** — browser-like headers are required; check `client/muse_http.py` still sends
  `sec-fetch-*`, `sec-ch-ua` and a current Chrome UA.
- **`auth_check` 401, or cookies rejected** — the session expired. Re-export cookies (step 2).
- **Several stages fail, or a shape/field check fails** — the protocol likely moved. Run
  `muse-beeper-update` to find out what changed, then update the baseline, the client and this suite.
- **Do not fix the client or loosen a check from here.** Verify only reports. Fixes belong to
  `muse-beeper-update`, which decides whether to patch or rebuild.
- Record the outcome in `docs/2026-12-03-study/client-verification.md`, keeping observed, implemented
  and verified behavior separate, and never paste session ids or account identifiers into the docs.
