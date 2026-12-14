---
name: updating-skills
description: Devin-native wrapper over .agents/skills/updating-skills for updating .devin/skills/ and upstreaming proven improvements to .agents/skills/ while keeping the AGENTS.md Skill Registry accurate.
license: Apache-2.0
compatibility: Devin Linux VM working in vanta-jack/study-beeper-muse.
metadata:
  repository: vanta-jack/study-beeper-muse
  derived_from: .agents/skills/updating-skills
---

# updating-skills (Devin)

Devin-native execution of `.agents/skills/updating-skills`. Follows every principle in the canonical
skill while using Devin's git/PR and messaging workflow.

## Workflow

1. **While stabilizing drift (before human greenlight):**
   - Update only `.devin/skills/<skill>/SKILL.md` with what is needed to stabilize the run.
   - Mark `.devin/` as `ahead-unmerged` in the `AGENTS.md` **Skill Registry**.
2. **After human greenlight (via `message_user`):**
   - Strip Devin-only tool names (`computer`, `request_secret`, `message_user`, `:29229`) and port
     the proven workflow improvement into `.agents/skills/<skill>/SKILL.md` (and shared scripts if
     applicable).
   - Sync `.devin/skills/<skill>/SKILL.md` with the updated canonical baseline.
   - If another `.<vendor>/` row exists in `AGENTS.md` and was not synced in this PR, set its
     `Status` to `behind`.
3. **Validate, commit, and record the SHA:**
   - Run `python3 -m unittest discover tests -v`.
   - Commit the substantive skill changes, read `git rev-parse --short HEAD`, and record that exact
     short SHA, today's `Commit Date`, updated `Skills` list, and `Status: latest` in `AGENTS.md`
     for both `.agents/` and `.devin/`.
   - Commit the `AGENTS.md` registry update, push, and update the PR via `fetch_pr_template` +
     `git_update_pr` (or `git_create_pr` for a new PR). Never merge unless asked.
