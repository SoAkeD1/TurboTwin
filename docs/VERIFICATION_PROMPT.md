# Pre-submission verification prompt — TurboTwin

**How to use:** open this repo in Claude Code (or any coding agent), paste everything below the line, and let it run. It must finish with the report described in §8. Re-run it after every change before you submit.

---

You are a strict, sceptical reviewer doing the final pre-submission check of **TurboTwin**, a predictive-maintenance digital twin (Python + numpy backend, vanilla-JS dashboard). Assume nothing works until you have seen it work. Do not trust the README, comments or earlier reports: verify by running things. Fix every problem you find, then re-verify. Never weaken a test, delete a feature, or edit a number in the docs to hide a failure.

## 1. Fresh-clone build (nothing may depend on local leftovers)
1. Clone the repo into a new empty temp folder. Do not reuse any existing `data/`, `models/` or `__pycache__`.
2. `pip install -r requirements.txt` (numpy, optional matplotlib) — note anything else that turns out to be needed.
3. `python -m unittest discover -s tests -v` → all pass.
4. `python -m turbotwin serve` works straight after clone using the committed model (no "run training first" surprise).
5. `python -m turbotwin all` completes; then `python run.py serve` also works from a different working directory.

## 2. Reproducibility — every published number must be regenerated, not typed
1. Re-run `python -m turbotwin all`. Diff `reports/eval_metrics.json` and `reports/train_metrics.json` against the committed versions: they must be identical (seeded).
2. For **every number in README.md** (RMSE, PHM08 score, band coverage, failures, unused life, threshold sweep, closed-loop table), find the command/file that produces it and confirm it matches exactly. Re-run the closed-loop experiment (6 engines, 1,000 ticks, seed 42, with and without auto-maintain) and compare.
3. Any README number that cannot be reproduced → fix the code or the README so they agree, and say which.

## 3. Hard-coding audit (make it real)
Search the dashboard (`dashboard/*.js|html`) and backend for literals that *describe system behaviour* but are typed instead of read from the source of truth. Examples to hunt: thresholds (60 / 25 / 10 cycles), derate load (80%), RUL cap (125), window length (30), sensor count (21), engine count, speed limits, "calibrated" claims, result sentences with numbers, what-if assumptions.
- Every such value shown in the UI must come from the API (`/api/state` config or `/api/report`), which reads it from the Python constant/policy actually used.
- Every claim shown in the UI (e.g. a "calibrated" stamp, a RESULT sentence) must be computed from real data and must change if the data changes.
- Allowed literals: the product name, the tagline, section titles, colours, layout sizes.
- Verify by changing one backend value (e.g. `plan_threshold`) in a scratch run and confirming the UI text, the chart line and the controller behaviour all follow. Revert afterwards.

## 4. Every button, switch and control must work — reliably
Exercise each through the real UI in a browser **and** through the HTTP API, with the simulation running at 4+ cycles/s (so the page is refreshing while you click):

| Control | Expected, observable effect |
|---|---|
| Engine card click / Enter / Space | That engine becomes selected; Results title, facts and charts switch to it |
| **Maintain** (each engine) | Engine resets to cycle 0, twin restarts (Warming up), maintenance count +1, log entry with true cycles left |
| **Derate 80%** | Throttle shows 80%, RUL at current load rises, button flips to **Restore 100%**, log entry |
| **Restore 100%** | Throttle back to 100% and it **stays** there (the auto-policy must not instantly undo an operator action) |
| Maintain on a FAILED engine | Spare installed immediately |
| Derate on a FAILED engine | Disabled |
| Auto-derate switch | Server config changes; critical engines get / stop getting derated |
| Auto-maintain switch | Off → engines eventually fail and the failure counter rises; On → controller schedules maintenance |
| Speed slider | Tick rate changes (measure cycles per second before and after) |
| Section tracker links | Scroll to the section; the highlighted link follows scrolling, including back at the top |

Rules:
- **No lost clicks:** click each button 10× quickly while the page auto-refreshes. Every click must register (count the effects). Buttons must not be destroyed/recreated under the cursor; focus must survive a refresh.
- **Feedback within ~0.3 s** of a click (no waiting for the next 1-second poll).
- **API hardening:** `POST /api/command` with an unknown engine, unknown action, malformed JSON or missing fields → HTTP 400 with an error message, server keeps running. `GET` of a missing file or a `../` path → 404.
- No errors in the browser console during the whole session (ignore errors from tabs opened before the server was started).

## 5. Function-level correctness
- Simulator: damage monotonic, failure at damage = 1, derating extends life.
- Features: identical feature vector from the offline path and the live twin for the same history.
- Model: save → load gives identical predictions; predictions within [0, RUL cap].
- Controller: each status boundary (exactly 60, 25, 10) behaves as documented.
- Service: alerts latch until maintenance; operator override respected; no unbounded memory growth after 5,000 ticks.
- CLI: `generate`, `train`, `evaluate` (default and with `--test/--rul` on C-MAPSS-format files), `serve`, `all` all run.

## 6. Design and accessibility (Lab Notebook theme)
- Palette only: Paper #FAF8F3, Ink #1F2A44, Teal #00796B, Yellow #FFD54F (fill only, never text), Grey #6B7280, Red #C62828 (risk only).
- Every text/background pair ≥ 4.5:1 (compute it). Body ≥ 14 px, labels ≥ 12 px.
- Red/teal status always paired with ✓ / ✗ / ⚠ / ◐ text.
- At most one yellow highlighter in view. No layout breakage at 1280 px and 375 px widths.

## 7. Repository hygiene
- No secrets, tokens, personal data or absolute local paths committed. `.gitignore` covers generated data.
- README links and images all resolve. LICENSE present. Commit history clean.

## 8. Report (required output)
Write `docs/VERIFICATION_REPORT.md` containing:
1. A checklist of §1–§7 with **PASS / FIXED / FAIL** per item and the evidence (command + output summary, or screenshot).
2. A table of every hard-coded value found → what it now reads from.
3. Every bug found, its fix, and the test that now guards it.
4. Remaining known limitations (honest, not hidden).
5. Verdict: **READY TO SUBMIT** only if there are zero FAIL items; otherwise **NOT READY** with the list.
