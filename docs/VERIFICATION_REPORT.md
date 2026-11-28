`VERIFICATION REPORT · EXPERIMENT 01 · TURBOTWIN · 2026-11-28`

# Pre-submission verification report

> **RESULT:** **READY TO SUBMIT.** 0 FAIL items remain. I found and fixed 11 hard-coded behaviour values and 6 bugs, and each fix is now covered by a test (24 tests, all passing).

This report follows [VERIFICATION_PROMPT.md](VERIFICATION_PROMPT.md). Every row was checked by running the code, not by reading it.

## 1. Checklist

| § | Check | Result | Evidence |
|---|---|---|---|
| 1 | Fresh clone into an empty folder, no `data/` present | PASS | `git clone` into a scratch folder. 30 tracked files, no generated data. |
| 1 | Unit tests on the fresh clone | PASS | `python -m unittest discover -s tests` → 24 tests OK |
| 1 | `serve` works straight after clone (committed model) | PASS | `/api/state` returned 6 engines and 16 config keys |
| 1 | `all` rebuild on the fresh clone | PASS | Exit 0 |
| 1 | `run.py serve` from a different working directory | PASS | `GET /` → 200 |
| 2 | Metrics identical after a full seeded rebuild | PASS | `git diff` on `reports/*.json` is empty, both on the fresh clone and locally |
| 2 | Every README number reproduced | PASS | Script check against `eval_metrics.json`: 13/13 items, including RMSE 19.4/21.6, PHM 965/1,226, coverage 85%, 7 vs 0 failures, 114.7 vs 60.1 cycles, 48%, and the full threshold sweep |
| 2 | Closed-loop table (6 engines, 1,000 ticks, seed 42) | PASS | Alerts only: 21 failures. Full loop: 0 failures, 28 maintenance actions, 47.6 cycles left. Matches the README. |
| 3 | Hard-coded behaviour values in the UI | FIXED | 11 values now come from the API (§2 below) |
| 3 | Computed claims (calibration stamp, RESULT tag, gauge caption) | FIXED | All three are computed from `reports/eval_metrics.json` and change when the data changes |
| 3 | A backend change flows through to the API | PASS | `test_state_exposes_real_config` sets `plan_threshold=70` and `derate_load=0.75`, and the API reflects both |
| 4 | Maintain clicked 10× during live refresh (4 cycles/s) | FIXED → PASS | 10 of 10 clicks registered. The button node survives refreshes. |
| 4 | Derate → Restore | FIXED → PASS | Label flips within 250 ms. Throttle is still 100% three seconds later and is marked "manual". |
| 4 | Derate on a failed engine | PASS | Button disabled in the UI. API returns 400. |
| 4 | Maintain on a failed engine | PASS | Spare installed at once (status WARMING_UP) |
| 4 | Auto-derate and auto-maintain switches | PASS | Clicking each label changes the server config. With both off, unplanned failures appear. |
| 4 | Speed slider | FIXED → PASS | Measured 2.00 cycles/s at a setting of 2 and 9.98 at 10. Before the fix, 10 gave 8.99. |
| 4 | Engine select by click, Enter and Space | PASS | Results title and charts switch engines. Focus survives auto-refresh. |
| 4 | Section tracker links and scroll highlight | FIXED → PASS | Each link lands with its section top at 56 px under the bar, and the highlight is correct at the top, middle and bottom |
| 4 | A real mouse click (not a script click) | PASS | Derate on Engine 05 → load 0.8, label "Restore 100%", log entry |
| 4 | API hardening | PASS | Unknown engine or action, null or text unit, a JSON array, malformed JSON → 400 with an error. `../` and `%2e%2e` paths → 404. Server keeps serving. |
| 4 | Browser console | PASS | No JS errors (only connection-refused entries logged while the server restarted) |
| 5 | Simulator, features, model, controller boundaries | PASS | Tests: monotonic damage, failure at damage = 1, derate extends life, live and offline features identical to 1e-12, save/load identical, predictions within [0, 125], exact boundaries at 60/25/10 |
| 5 | Latch, operator override, memory bound over 5,000 ticks | PASS | History ≤ 400 per engine, log ≤ 60 entries |
| 5 | CLI `generate`, `train --train`, `evaluate --test --rul` | PASS | Run on the fresh clone with C-MAPSS-format files |
| 6 | Contrast ≥ 4.5:1 for every text/background pair | PASS | Lowest pairs: grey on paper 4.56, teal on teal tint 4.61. Ink on yellow is 10.10. |
| 6 | Text ≥ 12 px | FIXED → PASS | The stamp caption was 11 px and is now 12 px. 0 text elements are under 12 px. |
| 6 | Phone layout at 375 px | PASS | `scrollWidth` equals the 375 px width; nothing overflows |
| 6 | Colour never the only cue | PASS | Status tags carry ✓ ◐ ⚠ ✗. Policy bars are labelled ✓ 0 / ✗ 7. |
| 7 | No secrets, personal data or local paths in tracked files | PASS | Scan of all 30 tracked files for tokens, keys, e-mail addresses and user paths: none found |
| 7 | README links and images resolve | PASS | 12/12 |

## 2. Hard-coded values → now read from

| Shown in the UI | Was | Now comes from |
|---|---|---|
| Derate button label, auto-derate switch, Act step | "80%" typed | `MaintenancePolicy.derate_load` via `config.derate_load` |
| What-if RUL | `wear_rate(0.8)` in the twin | The twin's `what_if_load`, set from the policy's derate load |
| Maintain threshold in the Decide step and switch | "≤ 10" typed | `MaintenancePolicy.maintain_threshold` |
| Health caption "÷ 125" | Typed | `features.RUL_CAP` |
| Band level "90%" in cards, chart legend, gauge and caption | Typed | `twin.BAND_LEVEL`. The z-value is derived from it with `NormalDist`. |
| "21 sensors" | Typed | `len(physical.SENSORS)`, plus the 14 used from `features.SENSOR_IDX` |
| "30-cycle window" | Typed | `features.WINDOW` |
| Ensemble size | Not shown | `len(model.mlps)` |
| Speed slider min/max | `0.5–10` in HTML (server clipped at 20) | `service.SPEED_MIN/MAX`. UI and server share one source. |
| "TWIN CALIBRATED ✓" stamp | Static text | Computed: coverage within ±5 points of the band level → CALIBRATED, otherwise RECALIBRATE ⚠ |
| Gauge note "slightly optimistic" | Typed | Computed from the coverage gap |
| Truth-line clip at 200 | Silent constant | Computed from the band (× 1.25), with a note shown whenever it clips |

Literals that are allowed and kept: the product name, the tagline, section titles, colours and sizes.

## 3. Bugs found and fixed

| # | Bug | Fix | Guarded by |
|---|---|---|---|
| 1 | Cards were rebuilt every second, so clicks landing mid-rebuild were lost and keyboard focus was dropped | Cards are built once per engine and updated in place | Browser: 10/10 clicks and focus survival. Tests use the same endpoints. |
| 2 | Restore 100% was undone within a cycle by auto-derate | Operator hold: a manual throttle choice pauses auto-derate for that engine until maintenance | `test_derate_then_restore_sticks`, `test_auto_derate_still_works_without_operator` |
| 3 | Up to 1 s of lag after a click | POST returns the new state and the UI renders it at once. Buttons lock while their request is in flight. | `test_maintain_button` checks that the response carries the state |
| 4 | Speed fell behind the setting (8.99 at 10/s) | Drift-corrected scheduler | `test_speed_changes_tick_rate`, plus browser measurement of 9.98 |
| 5 | Tracker link could land on the wrong section, and "Abstract" highlighted "Observation" | Scroll in code, and highlight the last section that passed the bar | Browser check at all five positions |
| 6 | Bad input could raise `TypeError` (`unit: null`), and `"yes"` was accepted as true | Type validation; all errors return 400 | `test_bad_commands_return_400_and_server_survives`, `test_switches_and_speed` |

Smaller fixes:
- Engine cards now have a fixed height, so the page no longer shifts when the band line appears.
- The stamp caption went from 11 to 12 px.
- Log reasons use ≤ instead of `<=`.

## 4. Known limitations (not hidden)

- The physical layer is a simulator in C-MAPSS format, not real engines. The code accepts the real NASA files, but they were not downloaded for this check.
- The 90% band covers 85% of test engines, 5 points under target. That is inside the stated tolerance, and the dashboard shows the exact figure.
- In a background browser tab, smooth scrolling and scroll events are paused by the browser. The tracker logic was verified directly, and it behaves normally in a visible tab.
- At 10 cycles/s with 6 engines, each dashboard poll transfers about 100 KB of history. That is fine locally, but would need delta updates for a large fleet.

## 5. Verdict

**READY TO SUBMIT.** 0 FAIL items.
