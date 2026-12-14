# AGENTS.md

Entry point for any AI agent (any vendor) working in this repo on a VM with a human in the loop.

## What this repo is

An architectural exploration and reverse-engineering study of how Beeper's `muse` bridge connects
to Muse. The current understanding is in `WORKING-THEORY.md` (a dated snapshot, not final truth);
the evidence is in `docs/<date>-study/` and `traces/<date>-study/`. Ports to other transports
(e.g. Telegram) are downstream feature requests, not the goal.

## Which skill to use

| Situation | Skill |
| --- | --- |
| "Does the known workflow still work?" | `.agents/skills/muse-beeper-verify` |
| verify failed, Muse/Beeper shipped an update, or "has anything changed?" | `.agents/skills/muse-beeper-update` |
| Updating any skill (`.agents/skills/` or `.<vendor>/skills/`) or upstreaming changes | `.agents/skills/updating-skills` |
| Porting or initializing a new vendor-specific `.<vendor>/skills/` layer | `.agents/skills/vendor-porting-guide` |

Verify never fixes anything. Update proposes whether to **patch** the current client or **rebuild**
from a fresh capture, following its "Patch or rebuild" rules rather than the path of least
resistance, and changes nothing until the human explicitly confirms the plan.

## Getting a fresh VM ready

```bash
bash scripts/setup/bootstrap_vm.sh   # deps, .env from .env.example, Chrome with CDP on muse.ai, Beeper Desktop
python scripts/doctor.py             # prints what is ready, and every AGENT / HUMAN action still needed
```

Rerun `doctor.py` until it exits 0, then run a skill.

## Human in the loop

Only a human can provide these. Ask for them; never work around them.

| Need | When | How |
| --- | --- | --- |
| `MUSE_EMAIL`, `BEEPER_EMAIL` | first run | Accounts the human owns or controls; write them into `.env` |
| Muse 6-digit OTP | cookie export missing or expired | Agent enters the email at muse.ai in the CDP Chrome; human relays the code |
| Beeper login code | optional Beeper bridge checks | Agent signs in to Beeper Desktop; human relays the code; then `scripts/capture/beeper_token.py` |
| Beeper Recovery Key | Beeper Desktop asks for it after the login code | Human enters it directly into Beeper Desktop or supplies it via a secure secret prompt, never in chat; agent never persists it |
| Confirm patch or rebuild | after every `muse-beeper-update` discovery that finds drift | Agent presents the drift report and a proposed plan, then waits for an explicit yes; nothing in the repo changes before it |
| A decision | a new attestation/proof step appears, or drift can't be explained | Stop and report; do not weaken checks |

Never use purchased, resold or shared accounts, or accounts the human does not control.

## Ground rules

- Read-only toward accounts unless the human asks otherwise: no messages, no side-chat changes, no approvals.
- Secrets (`hatch_*` cookies, gateway/notary tokens, `frl_access_token`, Beeper tokens, raw captures)
  stay outside git, `.env`, reports and docs. Sanitize every capture with `scripts/analysis/sanitize_trace.py`.
- Keep reported, implemented and verified behavior separate in every doc you touch.
- When a run changes the picture, update `WORKING-THEORY.md` and bump its `last-update` and `commit`.

## Vendor playbooks & skill updates

- **Canonical baseline:** `.agents/skills/` (vendor-agnostic). Only create a `.<vendor>/skills/`
  layer when vendor-native tools give more consistent outcomes.
- **Updating skills (principles & playbook):** follow
  [`.agents/skills/updating-skills/SKILL.md`](.agents/skills/updating-skills/SKILL.md).
- **Porting a new vendor:** follow
  [`.agents/skills/vendor-porting-guide/SKILL.md`](.agents/skills/vendor-porting-guide/SKILL.md).

## Skill Registry

Maintain this table whenever any skill under `.agents/skills/` or `.<vendor>/skills/` is added or
updated (see `updating-skills`).

| Vendor | Skills | Last Updated Commit | Commit Date | Status |
| --- | --- | --- | --- | --- |
| `.agents/` | `muse-beeper-verify`, `muse-beeper-update`, `updating-skills`, `vendor-porting-guide` | `a89ea05` | `2026-12-14` | `latest` |
| `.devin/` | `muse-beeper-verify`, `muse-beeper-update`, `updating-skills` | `a89ea05` | `2026-12-14` | `latest` |
