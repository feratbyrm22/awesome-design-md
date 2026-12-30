# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A curated collection of `DESIGN.md` files ([Google Stitch format](https://stitch.withgoogle.com/docs/design-md/specification/)), each describing one website's visual language so AI agents can generate matching UI. Public fork of `VoltAgent/awesome-design-md`. Content only: there is no build, test suite or CI.

## Checks

Run from the repository root.

```bash
# Slugs in design-md/ vs. slugs linked in README.md (">" = folder with no README entry)
diff <(grep -o 'getdesign.md/[^/]*/design-md' README.md | cut -d/ -f2 | sort -u) <(ls design-md | sort)

# Folder count vs. README badge
ls design-md | wc -l; grep -o 'count-[0-9]*' README.md

# Section outline of one file (files run to 850 lines; read the section you need)
grep -n '^## ' design-md/<slug>/DESIGN.md

# Lint one file (needs network for npx)
npx -y @google/design.md lint design-md/<slug>/DESIGN.md
```

Lint has many existing findings (41 files report errors, all of them unitless dimensions such as `letterSpacing: 0`), so compare a file's results before and after your edit instead of aiming for zero.

The exit code is 0 even when the front matter could not be read, in which case nothing was checked. Watch for these two warnings:

- `Nested mappings are not allowed...`: invalid YAML, caused by an unquoted `description` containing `: `. Affects `elevenlabs`, `raycast` and `supabase`. Quote such descriptions.
- `No YAML content found`: the file uses the older format described below.

## Structure

One slug ties everything together: the folder `design-md/<slug>/`, the URL `https://getdesign.md/<slug>/design-md`, and the entry under a category heading in README's `## Collection`. Slugs may contain dots (`linear.app`, `x.ai`) or a year for the retro series (`dell-1996`).

- `design-md/<slug>/DESIGN.md` is the actual content.
- `design-md/<slug>/README.md` is only a stub that points to getdesign.md.
- Adding or removing an entry therefore means changing the folder, its stub, the README line and the README count badge together. `slack` currently has a `DESIGN.md` but no stub or README line.

### Two DESIGN.md formats coexist

**Current format (most files).** YAML front matter, then unnumbered sections: Overview, Colors, Typography, Layout, Elevation & Depth, Shapes, Components, Do's and Don'ts, and usually Responsive Behavior, Iteration Guide and Known Gaps.

- Front matter keys: `version`, `name`, `description`, `colors`, `typography`, `rounded`, `spacing`, `components`.
- `components` refer to the other groups by token, e.g. `backgroundColor: "{colors.canvas}"`, `typography: "{typography.body-sm}"`. Renaming or removing a token breaks those references, and the prose below also names tokens and hex values, so change all of them together.

**Older format.** No front matter, nine numbered sections from `## 1. Visual Theme & Atmosphere` to `## 9. Agent Prompt Guide`. List these files with `grep -L '^version:' design-md/*/DESIGN.md`. The "What's Inside Each DESIGN.md" table in README describes this older format, not the current one.

When editing a file, keep the format it already uses.

## Conventions

- Upstream accepts fixes to existing files (open an issue first, give before/after rationale) but not pull requests that add a new `DESIGN.md`. See `CONTRIBUTING.md`.
- Compare values against the live site before changing them.
- README and `CONTRIBUTING.md` mention `preview.html` and `preview-dark.html`, but those files are no longer in the repository. Previews are on getdesign.md.
- Some `name` values in front matter are altered spellings (`Stripi`, `Slacc`, `Supabaze`). The commit that normalized all names (`e06a966`) kept those spellings, so treat them as intentional.
