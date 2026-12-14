---
name: updating-skills
description: Playbook and principles for updating vendor-agnostic (.agents/skills/) and vendor-specific (.<vendor>/skills/) skills in this repository, upstreaming proven innovations after human greenlight, and keeping the AGENTS.md Skill Registry accurate.
license: Apache-2.0
compatibility: Any AI coding agent or CLI runtime working in vanta-jack/study-beeper-muse.
metadata:
  repository: vanta-jack/study-beeper-muse
  canonical_root: .agents/skills/
---

# updating-skills

Principles and step-by-step playbook for updating any skill in `study-beeper-muse` — whether
canonical (`.agents/skills/`) or vendor-specific (`.<vendor>/skills/`). For initializing a brand
new vendor folder, see `.agents/skills/vendor-porting-guide/SKILL.md`.

## Principles

1. **`.agents/skills/` is the canonical baseline.** Every vendor starts from it and inherits its
   improvements. Vendor-agnostic fixes and proven protocol updates belong here.
2. **Stabilize first, upstream second.** When tackling new drift or runtime friction from a
   vendor-specific skill, you may iterate on `.<vendor>/skills/` freely without editing
   `.agents/skills/` mid-flight. You are under **no obligation** to update `.agents/skills/` until
   **after** the human greenlights the stabilized changes to `study-beeper-muse`.
3. **Upstream once proven.** After the human greenlights the stabilized changes, strip out
   vendor-only tool names and port the proven workflow improvement back into `.agents/skills/` so
   every other vendor benefits on future runs.
4. **Never fork shared Python logic.** Keep executable scripts single-source-of-truth under
   `.agents/skills/*/scripts/` and `scripts/`. Vendor skills wrap tool/ergonomics guidance around
   the shared scripts.
5. **Preserve core invariants.** Never weaken verification checks, bypass the mandatory human
   confirmation gate in `muse-beeper-update`, persist secrets, or use non-user-owned accounts.
6. **Keep `AGENTS.md` in sync.** Every skill edit updates the **Skill Registry** table in
   `AGENTS.md`.

## Step-by-step playbook

### Case A — Updating a vendor-specific skill mid-investigation (pre-greenlight)

1. Edit only `.<vendor>/skills/<skill>/SKILL.md` (and any vendor-only metadata).
2. In `AGENTS.md` **Skill Registry**, set that vendor row's `Status` to `ahead-unmerged`, update
   `Commit Date`, and record the commit SHA.
3. Run `python -m unittest discover tests` to verify Agent Skills frontmatter and registry checks.

### Case B — Upstreaming to `.agents/skills/` (post-greenlight) or updating `.agents/skills/` directly

1. Apply the vendor-agnostic changes to `.agents/skills/<skill>/SKILL.md` (and shared scripts under
   `.agents/skills/<skill>/scripts/` if needed). Keep vendor-specific tool names out of
   `.agents/skills/`.
2. Sync any existing `.<vendor>/skills/<skill>/SKILL.md` that you operate in so it matches the new
   canonical baseline (any other vendor folder not synced in this PR should have its `Status` in
   `AGENTS.md` marked `behind`).
3. Update `tests/test_skills.py` if a new skill was added or skill structure changed, and update the
   skill table in `README.md` if the skill list changed.
4. Run `python -m unittest discover tests` and confirm all tests pass.
5. Commit the substantive skill changes and capture the short SHA (`git rev-parse --short HEAD`).
6. Update the **Skill Registry** table in `AGENTS.md` with the exact `Last Updated Commit` SHA,
   `Commit Date` (`YYYY-MM-DD`), `Skills` list, and `Status` (`latest` / `ahead-unmerged` /
   `behind`), then commit that metadata update.

## Status values in `AGENTS.md`

| Status | Meaning |
| --- | --- |
| `latest` | In sync with the current `.agents/skills/` baseline |
| `ahead-unmerged` | Vendor skill has an in-flight innovation awaiting human greenlight before upstreaming |
| `behind` | `.agents/skills/` moved ahead since this vendor layer was last synced |
