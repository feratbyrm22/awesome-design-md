# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A docs-only collection of `DESIGN.md` files ([Google Stitch format](https://stitch.withgoogle.com/docs/design-md/specification/)): plain-text design systems extracted from real websites, which users copy into their own project so an AI agent can build matching UI. This is a public fork of `VoltAgent/awesome-design-md`. There is no build, linter, test suite or dependency manifest.

## Structure

An entry is spread over three places joined by one slug, which is the folder name and also the getdesign.md URL segment (dots are allowed, e.g. `linear.app`):

- `design-md/<slug>/DESIGN.md`: the design system itself.
- `design-md/<slug>/README.md`: a short stub pointing to `https://getdesign.md/<slug>/design-md`.
- Root `README.md`: one line under the matching `###` category in `## Collection`, plus the `DESIGN.md%20count-N` badge.

## Checks

Run from the repo root in bash. These stand in for tests.

```bash
# Folders vs README links (no output = in sync)
diff <(grep -o 'getdesign.md/[^/]*/design-md' README.md | cut -d/ -f2 | sort) <(ls design-md | sort)

# Folder count vs badge
ls design-md | wc -l; grep -o 'DESIGN.md%20count-[0-9]*' README.md

# Front matter parses as YAML (needs PyYAML; for one entry, replace the glob with its path)
for f in design-md/*/DESIGN.md; do
  [ "$(head -1 "$f")" = "---" ] || continue
  awk '/^---/{n++; next} n==1' "$f" | python3 -c 'import sys,yaml; yaml.safe_load(sys.stdin)' 2>/dev/null || echo "invalid YAML: $f"
done

# Outline of one entry; files reach ~44 KB, so read by section
grep -n '^## ' design-md/<slug>/DESIGN.md
```

Known failures on `main`: `slack` has no README line or stub, the badge is one behind the folder count, and the front matter of `elevenlabs`, `raycast` and `supabase` is invalid YAML (an unquoted `: ` inside `description`).

## Two DESIGN.md formats

Check which one a file uses before editing:

- **Current (most files)**: YAML front matter, then prose. Top-level keys are `version`, `name`, `description`, `colors`, `typography`, `rounded`, `spacing`, `components`. Sections start with `## Overview`, `## Colors`, `## Typography`.
- **Legacy**: no front matter, starts with `# Design System Inspired by <Brand>`, and has nine numbered sections (`## 1. Visual Theme & Atmosphere` to `## 9. Agent Prompt Guide`). List them with `grep -L '^version:' design-md/*/DESIGN.md`. The root README's "What's Inside" table describes only this format.

In the current format, the front matter is the source of truth for values. `components` refer to tokens as `"{colors.primary}"` or `"{typography.button-md}"`, and the prose repeats many values and token names. When you change or rename a token, search the whole file for both the token name and the old value.

## Editing rules

- Values must match the live site. Do not invent tokens; most current files have a `## Known Gaps` section for what could not be determined.
- Altered brand names such as `Stripi`, `Slacc`, `Supabaze`, `Sentri`, `Shopifi` and `Superhumon` recur in names and descriptions and look intentional. Do not "correct" them as typos.
- `README.md` and `CONTRIBUTING.md` mention `preview.html` and `preview-dark.html`, but none exist in this repo; previews are on getdesign.md.
- Upstream does not accept new `DESIGN.md` files, only fixes to existing ones, and wants an issue opened first and a before/after rationale in the PR.
