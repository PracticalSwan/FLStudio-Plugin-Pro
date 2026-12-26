# Batch 10 — music production skills

**Disposition: PASS (2026-12-23, operator-approved; CI SUCCESS at `ca5634c`, both runners).** Eight authored production skills ship inside the package and serve to every client as MCP resources.

## What shipped

- `src/fl_studio_mcp/skills/` — eight SKILL.md files conforming to the agentskills.io spec (name = directory, ≤1024-char third-person description, bodies < 500 lines, one-level references), governed by `CONVENTIONS.md`:
  `harmony-and-progression`, `melody-and-motif`, `drum-programming-genre` (+ six genre packs: house/techno/trap/boombap/dnb/lofi), `bass-and-groove-lock`, `arrangement-architecture`, `sound-selection-and-layering`, `mixing-balance`, `mastering-and-delivery` (+ `references/delivery-targets.md`).
- Resources: `fl://skills` (index) and `fl://skills/{name}` (template), served verbatim from package data — one implementation, every client reads the same craft.
- Facts discipline: only primary-sourced numbers state facts (ITU-R BS.1770-5, EBU R 128, Spotify's normalization article, FL Studio manual); genre BPM/velocity windows and club levels are labeled community defaults; Apple stays explicitly unverified; YouTube's absence of an official target is stated. Licensing: Open Music Theory attributed by link (CC BY-SA — paraphrased, no embedded text); Attack Magazine paraphrased.
- `tests/test_skills.py` (20 tests): frontmatter/name conformance, line budgets, one-level references, serving round-trip, and the anti-fabrication pin — every backticked action a skill names must exist as a literal `call("...")` string in the tool registry (it caught 8 invented actions across drafts, all fixed by the builders).

## Quality mechanisms (operator bar → implementation)

genuine → sourced-facts rule + anti-fabrication pin; top-grade → parameter tables with defaults/ranges/why, acceptance checks paired with anti-patterns; easy to follow → one default + escape hatch per parameter, worked examples with exact calls and readback shapes; creative/variability → ≥3 declared variation axes per skill, optional variation seed in project notes; high-quality → acceptance checks are machine-executable through verified actions or measurements, never invented.

## Live qualification (evidence `evidence/batch10/evals_20261223.jsonl`, drivers `eval_live_20261223.py` + `eval_master_i2_20261223.py`)

- **Arrangement (offline)**: 4-section 48-bar form built through `flp_builder` sections — marker-per-section, adjacent element diff ≥ 1, bars window, no orphan clips, explicit lengths clamped to pattern span while implicit tiling stays deliberate. PASS.
- **Harmony + melody (live, disposable project, in-memory only)**: the ii-V-I worked example executed through the real tools — 18 notes written, bar-by-bar Dm7/G7/Cmaj7, authentic cadence verified by score readback, motif written with 25 % rest density and a varied recurrence. PASS. **Live finding folded into the skill**: the analyzer reads a bare ii-V-I as G major (0.905 confidence) — the acceptance check now treats the analyzer key as advisory and the declared key as ground truth.
- **Drums (live)**: techno pack kick grid written to step sequence — onsets exactly {0,4,8,12,16,20,24,28}, swing zero; hat checks honestly marked not executable on the single-channel disposable. PASS.
- **Mastering closed-loop (FL-closed window, 3 iterations = the cap)**: dry −19.90 LUFS → chain graft −20.68 (factory preset is gentle) → iteration 2 master-fader route → −14.35 LUFS but TP −13.05 over the ceiling path → iteration 3 `fit_eq2_master` (`auto_load_plugins=True`, **22/22 verified parameter writes**, checkpointed) → final render **−14.38 LUFS (offset 0.38 ≤ 0.5), TP −13.1 ≤ −1 ceiling. PASS at the cap.**
- **Findings folded back into the skills**: the master fader caps at +5.6 dB, so shortfalls larger than ~5 dB must route through the limiter input/ceiling (text sharpened with the live number); first-ever saves of command-line-opened projects refuse by design (MRU staged with backup/restore for the eval saves — local maintainer record, not published).

## Follow-up qualification (2026-12-25)

The deferred coverage row closed live: trap / boom-bap / drum'n'bass / techno briefs verified against the genre packs on a five-channel disposable (grids, velocity bands, swing windows, hat rolls, ghost snares, swing-scope silence — the hat checks the single-channel 2026-12-23 eval had to skip are now executable), plus existing-multitrack editing and VST tasks (Fruity Delay 3 load → describe → preset stepping with fresh fingerprints → parameter targeting with restore → malformed-argument refusal keeping the bridge live). Harness + JSONL: `evidence/batch10/eval_genres_20261225.py`, `eval_multitrack_vst_20261225.py`, `evals_20261225.jsonl` (private). The same session delivered automatic Piano-roll receipt recovery (`flmcp recover --verify-readback`, `not_applied` status — see CHANGELOG) and fixed the P1 trigger drift (unpaced key posting merging in FL's two-column Tools menu — paced posting, verified live end-to-end); the recovery path was proven live against a real lost callback (not_applied + re-dispatch, same generation).

## Boundaries recorded

Mono fold-down has no offline tool (declared human listen + correlation proxies); swing is rack-wide only; no per-channel swing action; `emit_melody` cannot write rests (use `add_notes`); `emit_chord_progression` writes closed root-position voicings; `flp_build` channels expose no pitch field (tuning applies live after reopen); no motif-analysis action (recurrence checks compute on the score readback); renders refuse while FL runs and export the default arrangement only.
