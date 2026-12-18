# QuixBugs Python Subset - Provenance

- **Upstream:** https://github.com/jkoppel/QuixBugs
- **Pinned commit:** `4257f44b0ff1181dedaedee6a447e133219fcebf`
- **Retrieved:** 2026-12-18
- **Licence:** MIT (copyright 2017-2019 James Koppel); see `LICENSE`. `legal_notes.txt` records the Quixey IP background.
- **What was copied:** `python_programs/`, `correct_python_programs/`, `python_testcases/`, `json_testcases/`, `conftest.py`, `LICENSE`, `README.md`, `legal_notes.txt`. Java sources, Gradle files and PDFs were not copied.
- **Modifications:** none to the copied Python files. Added `gold_patches/` (unified diffs from buggy to correct Python programs) and this provenance note.
- **Verification:** on 2026-12-18, all 40 test files were executed against the buggy and correct programs with per-file and per-test hard timeouts. Every task has at least one fail-to-pass test (total 187) and pass-to-pass tests (total 89). Three tasks (`bitcount`, `find_first_in_sorted`, `sqrt`) do not finish as a whole file on the buggy version and require isolated timeouts.
- **Note:** QuixBugs is a public, small-scale benchmark of 40 classic algorithms with one-line defects. It is useful for smoke-testing the pipeline but is not representative of repository-scale debugging and may be contaminated in model training data.
