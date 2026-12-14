---
name: muse-beeper-verify
description: Devin-native wrapper over .agents/skills/muse-beeper-verify to re-run the known Beeper/Muse connection workflow end to end using Devin's VM, Chrome CDP (:29229), computer tool, and request_secret flow.
license: Apache-2.0
compatibility: Devin Linux VM with pre-running Chrome CDP on http://localhost:29229, Python 3.10+, and requirements.txt.
metadata:
  repository: vanta-jack/study-beeper-muse
  derived_from: .agents/skills/muse-beeper-verify
  baseline: docs/2026-12-03-study/protocol-baseline.json
---

# muse-beeper-verify (Devin)

Devin-native execution of `.agents/skills/muse-beeper-verify`. Follows every invariant of the
canonical skill (read-only, report-only, never weakens checks or fixes client code) while using
Devin's built-in VM and GUI tools.

## Devin runtime defaults

- **Chrome CDP:** Devin's pre-running Chrome exposes CDP at `http://localhost:29229` (matches
  `CHROME_CDP` in `.env.example`). Do not relaunch Chrome unless required.
- **Browser & Beeper GUI:** Use the `computer` tool to drive `muse.ai` sign-in and Beeper Desktop.
  If switching away from a remembered Muse account shows `"Your login session expired"`, reload
  `muse.ai` before entering the new email.
- **Beeper Recovery Key:** Never ask the user to paste the Recovery Key in chat. Present the
  three-choice `message_user` question (skip / session-only / save for future sessions), then call
  `request_secret` and type the secret into Beeper Desktop only after verifying input focus from a
  screenshot.
- **Stale Beeper Desktop token:** If `beeper_token.py` reports 401 while Beeper Desktop still
  displays "Connect Chat Accounts", log out of Beeper Desktop via `computer`, sign back in with
  `BEEPER_EMAIL` + user-relayed code + Recovery Key, then re-run `scripts/capture/beeper_token.py`
  (scans `index.db*`, `account.db*`, and LevelDB).

## Steps

1. Run `python3 scripts/doctor.py` (or `bash scripts/setup/bootstrap_vm.sh` first on a fresh VM).
   Resolve all `AGENT` items yourself; ask the user via `message_user` for `HUMAN` items (emails,
   6-digit OTPs, Recovery Key).
2. If `live.cookies` or `live.auth_check` fails, sign in to `https://muse.ai` via `computer`,
   relay the OTP from the user, and run `python3 scripts/capture/dumpcookies.py`.
3. Run the canonical verifier:
   ```bash
   python3 .agents/skills/muse-beeper-verify/scripts/verify.py --report .drift/verify.json
   ```
   Use `--offline` when no account is available.
4. Report pass/fail per stage. Exit `0` = pass, `1` = stage failed (hand off to
   `muse-beeper-update`), `2` = setup problem.

## Maintenance rule

If you improve this skill during a run, mark `.devin/` as `ahead-unmerged` in the `AGENTS.md` Skill
Registry; once the user greenlights the stabilized changes, upstream the vendor-agnostic parts to
`.agents/skills/muse-beeper-verify/` and update both rows in `AGENTS.md` (see
`.agents/skills/vendor-porting-guide/SKILL.md`).
