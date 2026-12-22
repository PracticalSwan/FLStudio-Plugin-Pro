# Music production skill conventions (Batch 10)

These rules govern every SKILL.md in this directory. They exist so an AI client
can follow each skill deterministically and so every claim stays sourced.

## File contract (agentskills.io spec)

- Directory name = `name` frontmatter: 1–64 chars, lowercase/digits/hyphens, no
  leading/trailing/double hyphens.
- `description` frontmatter: third person, ≤1024 chars, says WHAT it does and
  WHEN to use it (trigger words included).
- Body: < 500 lines / < 5000 tokens. Files in `references/` are one level deep
  and linked from the body exactly once each.
- Optional `metadata` frontmatter map (genre, bpm window, sources date).
- Everything is English, UTF-8, no BOM.

## Content rules

1. **Sourced facts vs community defaults.** Numbers with a primary source (ITU
   BS.1770-5, EBU R 128, Spotify's published normalization article, FL Studio
   manual) are stated as facts with the source named once. Everything else —
   genre BPM windows, velocity maps, club levels — is labeled "community
   default (tune freely)". Never invent a version, URL or citation.
2. **One default + an escape hatch.** Each deterministic parameter has ONE
   default. After the default: "If the user overrides X, follow the user."
   No option menus where a default suffices.
3. **Parameter tables.** Columns: parameter | default | range | why. Units
   explicit (bars, steps, dB, LUFS, Hz, %).
4. **Acceptance checks.** Each check is executable through an existing `fl_*`
   tool action (exact name, verified against `src/fl_studio_mcp/tools/`) or a
   measurement (`audio_loudness_report`, render + parse) or explicitly marked
   "human listen". A check that cannot be run must not be written.
5. **Anti-patterns.** Each paired with the acceptance check that detects it, so
   the agent can self-correct, not just be warned.
6. **Variation axes.** ≥3 declared axes per skill with how to choose between
   them; an optional variation seed recorded in project notes makes
   "same vibe, different" reproducible.
7. **Worked example.** One realistic end-to-end scenario with the exact tool
   calls and the expected readback shape.
8. **Known FL boundaries to respect** (verified live 2026-12, see
   docs/LIMITATIONS.md): CLI renders refuse while FL runs and export the
   default arrangement only; mp3 CLI export fails on the tested install; stems
   are offline per-track derivations; the sample rate is not stored in the FLP
   format the builder handles; live meters are not absolute level transfer;
   `changedFlag` misses script-side edits; preset stepping wraps and applies
   after the callback; browser selection cannot attach samples; unvetted .fst
   loads can open a modal missing-plugin dialog.

## Voice

Imperative, short sentences, no marketing. Explain the why in one line where it
prevents a wrong decision. The reader is an AI agent driving FL Studio through
this server's tools — write to that reader.
