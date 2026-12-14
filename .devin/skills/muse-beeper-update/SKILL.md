---
name: muse-beeper-update
description: Devin-native wrapper over .agents/skills/muse-beeper-update to re-discover Muse/Beeper protocol drift, stop at the mandatory human confirmation gate, and apply confirmed record/patch/rebuild updates.
license: Apache-2.0
compatibility: Devin Linux VM with pre-running Chrome CDP on http://localhost:29229, Python 3.10+, and requirements.txt.
metadata:
  repository: vanta-jack/study-beeper-muse
  derived_from: .agents/skills/muse-beeper-update
  baseline: docs/2026-12-03-study/protocol-baseline.json
---

# muse-beeper-update (Devin)

Devin-native execution of `.agents/skills/muse-beeper-update`. Preserves all canonical rules:
read-only discovery, strict `additive` / `breaking` / `model` classification, rebuild-over-shims
criteria, and the **mandatory human confirmation gate** before any repository edit.

## Devin runtime defaults

- **Chrome CDP (`:29229`) & capture:** Start
  `python3 scripts/capture/cdplog.py http://localhost:29229 ~/capture/muse-YYYY-MM-DD.jsonl --reload`
  in a background `exec` shell before signing in to `muse.ai` via `computer`. Keep raw captures in
  `~/capture/` (outside git) and sanitize with `scripts/analysis/sanitize_trace.py` before
  committing.
- **Beeper sign-in & Recovery Key:** If Beeper's token returns 401, log out of Beeper Desktop via
  `computer`, sign back in with `BEEPER_EMAIL` + user-relayed OTP, and obtain the Recovery Key via
  `request_secret` (never in chat). Connecting Muse inside Beeper triggers a second Muse 6-digit
  OTP and may require disconnecting an existing Muse account in Beeper Account Settings (free tier
  allows one account per platform). Run `python3 scripts/capture/beeper_token.py` once unlocked.

## Steps

1. Run `python3 scripts/doctor.py` and resolve remaining `AGENT` / `HUMAN` items.
2. Run the canonical discovery script:
   ```bash
   python3 .agents/skills/muse-beeper-update/scripts/discover.py --report .drift/report.json
   ```
3. Investigate every drift item per `.agents/skills/muse-beeper-update/SKILL.md` §2 (descriptors,
   baseline routes, missing probes, Beeper flows/version, sanitized CDP diff).
4. **Stop for explicit human confirmation (`message_user`, `block_on_user=true`):** present the
   drift items with severities, the script's recommendation (`record` / `patch` / `rebuild`), what
   you observed vs. inferred, and the exact files you propose to touch. Change nothing in git until
   the user explicitly confirms.
5. After confirmation, apply the update per `.agents/skills/muse-beeper-update/SKILL.md` §5:
   - Refresh `protocol-baseline.json`, `rpc-routes.jsonl`, `scripts/analysis/js-chunk-urls.txt`,
     and save redacted reports under `traces/<study>/runs/<YYYY-MM-DD>/`.
   - Update `protocol-findings.md`, `client-verification.md`, `WORKING-THEORY.md` (bump
     `last-update` and `commit`), and `universal-spec.md` if core RPC/event schemas changed.
   - Run `python3 -m unittest discover tests`, live `verify.py`, and a post-record `discover.py`
     confirming 0 drift.
   - Open a PR via `fetch_pr_template` + `git_create_pr` (never merge unless asked).

## Maintenance & upstreaming rule

While stabilizing new drift, you may iterate on `.devin/skills/` without touching
`.agents/skills/` (mark `.devin/` as `ahead-unmerged` in `AGENTS.md`). Once the user greenlights
the stabilized changes, upstream the vendor-agnostic improvements into `.agents/skills/` and update
both rows in the `AGENTS.md` Skill Registry (see `.agents/skills/vendor-porting-guide/SKILL.md`).
