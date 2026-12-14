---
name: vendor-porting-guide
description: Guide for porting this repository's vendor-agnostic .agents/skills/ playbooks into an optional vendor-native .<vendor>/skills/ layer, upstreaming proven innovations back to .agents/skills/, and maintaining the Skill Registry table in AGENTS.md.
license: Apache-2.0
compatibility: Any AI coding agent or CLI runtime working in vanta-jack/study-beeper-muse.
metadata:
  repository: vanta-jack/study-beeper-muse
  canonical_root: .agents/skills/
---

# vendor-porting-guide

`.agents/skills/` is the canonical, vendor-agnostic playbook for this repository. Every vendor starts
from it. This guide defines when to stay vendor-agnostic, when and how to initialize a
vendor-native `.<vendor>/skills/` layer, how to upstream proven innovations, and how to keep the
Skill Registry in `AGENTS.md` current.

## 1. Default: stay on `.agents/skills/`

Do **not** create a `.<vendor>/skills/` folder by default. If your agent runtime can run
`.agents/skills/muse-beeper-verify` and `.agents/skills/muse-beeper-update` reliably as-is, use
them directly and leave the repository without a `.<vendor>/` directory.

Create a `.<vendor>/skills/` folder **only** when vendor-native tools or runtime conventions
(for example: a built-in secret-request tool, a desktop GUI tool, a fixed Chrome CDP port, or
vendor-specific skill metadata) give materially more consistent outcomes than improvising from the
generic spec.

## 2. Initialize `.<vendor>/skills/` from `.agents/skills/`

Every vendor folder must be initialized from the current `.agents/skills/` baseline — never
written from scratch in isolation:

1. Copy the relevant skill directories from `.agents/skills/<skill>/` into
   `.<vendor>/skills/<skill>/` (for example `.devin/skills/`, `.claude/skills/`, `.codex/skills/`).
2. Keep the executable Python scripts single-source-of-truth under `.agents/skills/*/scripts/` and
   `scripts/`. Vendor skills should invoke those shared scripts rather than forking protocol logic,
   unless a vendor runtime strictly requires a wrapper.
3. Add `derived_from: .agents/skills/<skill>` under `metadata` in each vendor `SKILL.md`
   frontmatter.
4. Layer only the vendor-native ergonomics on top (exact tool names, secret-handling flow, browser
   automation quirks, VM defaults). Preserve every ground rule from `AGENTS.md` and the canonical
   skill (read-only verification, mandatory human confirmation gate before any patch/rebuild/record,
   user-owned accounts only, secrets outside git).

## 3. Innovate first, upstream after greenlight

When the status quo shifts (protocol drift, new auth gate, broken tooling) and you are operating
through a vendor-specific skill:

1. **Stabilize in `.<vendor>/skills/` first.** You may iterate on your vendor skill freely while
   investigating and stabilizing the drift. You are under **no obligation** to edit
   `.agents/skills/` mid-flight.
2. **Wait for human greenlight.** Present the drift report, findings, and proposed changes per
   `muse-beeper-update` section 3.
3. **Upstream proven improvements to `.agents/skills/`.** Once the human greenlights the stabilized
   changes to `study-beeper-muse`, strip out vendor-only tool names and port the proven workflow
   improvement back into `.agents/skills/` so `.agents/skills/` stays the freshest baseline for
   every other vendor.

## 4. Maintain the Skill Registry in `AGENTS.md`

Whenever **any** skill is added or modified — whether in `.agents/skills/` or in any
`.<vendor>/skills/` — the agent making the change must update the **Skill Registry** table in
`AGENTS.md`:

| Vendor | Skills | Last Updated Commit | Commit Date | Status |
| --- | --- | --- | --- | --- |
| `.agents/` | `muse-beeper-verify`, `muse-beeper-update`, `vendor-porting-guide` | `<short-sha>` | `YYYY-MM-DD` | `latest` |
| `.<vendor>/` | `<comma-separated skill names>` | `<short-sha>` | `YYYY-MM-DD` | `latest` / `ahead-unmerged` / `behind` |

- `latest`: in sync with the canonical `.agents/skills/` baseline.
- `ahead-unmerged`: vendor skill has an in-flight innovation awaiting human greenlight before
  upstreaming to `.agents/skills/`.
- `behind`: `.agents/skills/` advanced since this vendor skill was last synced.
