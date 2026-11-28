`EXPERIMENT 01 · TURBOFAN FLEET · SUBJECT: TURBOTWIN`

# TurboTwin: a predictive-maintenance digital twin for a turbofan engine fleet

> **HYPOTHESIS:** *Predicted should mean prevented.*

TurboTwin mirrors a fleet of jet engines in software. Each engine has a twin that reads its sensors every flight cycle and predicts its **remaining useful life (RUL)** with a calibrated uncertainty band. The twin then **acts back on the engine**: it cuts the throttle to slow wear and schedules maintenance before the engine fails.

On 100 engines the model never saw, twin-driven maintenance caused **0 unplanned failures**, against 7 with a fixed-interval schedule. It also threw away **48% less useful engine life**: 60 cycles per engine instead of 115.

![TurboTwin live dashboard](docs/dashboard.jpg)

## Why this is a digital twin and not just a model

Kritzinger et al. (2018) separate three levels of physical–digital integration:

| Level | Data flow | TurboTwin |
|---|---|---|
| Digital model | manual, both ways | – |
| Digital shadow | automatic, physical → digital only | sensor stream → RUL estimate |
| **Digital twin** | **automatic, both ways** | **plus controller → throttle derate and maintenance commands back to the engine** |

## Architecture

```mermaid
flowchart LR
    subgraph Physical["Physical layer (simulated)"]
        E1["Engine 1..N<br/>degradation model<br/>21 sensors, C-MAPSS format"]
    end
    subgraph Bus["Messaging (MQTT-style topics)"]
        T["fleet/+/telemetry"]
        C["fleet/+/command"]
    end
    subgraph Twin["Digital twin layer"]
        W["30-cycle window<br/>mean + slope features"]
        M["Bagged MLP ensemble<br/>+ calibrated 90% band"]
        D["Drift vs own<br/>healthy baseline"]
    end
    subgraph Decide["Decision layer"]
        P["Maintenance policy<br/>on pessimistic RUL"]
    end
    UI["Dashboard<br/>(HTTP + JSON API)"]

    E1 -->|every cycle| T --> W --> M --> P
    W --> D
    P -->|derate / maintain| C --> E1
    M --> UI
    UI -->|operator commands| C
```

| Layer | File | What it does |
|---|---|---|
| Physical | [`turbotwin/physical.py`](turbotwin/physical.py) | Engines with unit-to-unit variation, initial wear and exponential-type damage growth, after the C-MAPSS damage-propagation idea (Saxena et al., 2008). Throttle affects wear (80% throttle → 64% wear rate). |
| Messaging | [`turbotwin/bus.py`](turbotwin/bus.py) | Pub/sub with MQTT wildcards (`+`, `#`). Replacing it with a real broker only touches this file. |
| Features | [`turbotwin/features.py`](turbotwin/features.py) | One function shared by training and the live twin, so the live features always match the training ones. |
| Models | [`turbotwin/models.py`](turbotwin/models.py) | Ridge baseline plus 5 MLPs bagged by engine, written in plain numpy with Adam and early stopping. Band = sqrt(ensemble spread² + calibrated residual²). |
| Twin | [`turbotwin/twin.py`](turbotwin/twin.py) | Per-engine state: RUL at the current load, 90% band, health index, sensor drift, a what-if RUL at 80% throttle, and history. |
| Decision | [`turbotwin/controller.py`](turbotwin/controller.py) | HEALTHY → PLAN (low ≤ 60) → CRITICAL (low ≤ 25: auto-derate) → auto-maintain (low ≤ 10). A manual throttle choice by the operator pauses auto-derate for that engine until maintenance. |
| Live system | [`turbotwin/service.py`](turbotwin/service.py) | Runs the fleet, twins and controller in a loop. Alerts latch until maintenance. |
| UI | [`dashboard/`](dashboard) | Vanilla JS, inline SVG and canvas, no CDN, works offline. Uses a "Lab Notebook" theme: a graph-paper background, Georgia titles, a line-icon set, test-tube health gauges and RESULT tags. All text meets 4.5:1 contrast. |

## Results

All numbers come from `python -m turbotwin all` (seeded, so they are reproducible) and are saved in [`reports/eval_metrics.json`](reports/eval_metrics.json).

**RUL accuracy**, C-MAPSS protocol: 100 unseen engines, each cut at a random cycle, with true RUL capped at 125.

| Model | RMSE (cycles) | PHM08 score (lower is better) |
|---|---|---|
| Ridge regression (baseline) | 21.6 | 1,226 |
| **Bagged MLP ensemble** | **19.4** | **965** |

Coverage of the 90% band on test engines: 85%, so the band is slightly optimistic.

**Maintenance decisions**: each of 100 unseen engines is replayed cycle by cycle until it fails.

| Policy | Unplanned failures | Mean useful life thrown away |
|---|---|---|
| Run to failure | 100 | 0 cycles |
| Fixed interval (every 142 cycles = 5th percentile of training lives) | 7 | 114.7 cycles |
| **Digital twin** (maintain when the band's low end ≤ 20 cycles) | **0** | **60.1 cycles** |

The threshold of 20 was fixed before testing. The sweep below is a sensitivity check and was not used to pick it:

| Twin threshold (cycles) | 5 | 10 | 15 | 20 | 30 | 40 |
|---|---|---|---|---|---|---|
| Unplanned failures | 0 | 0 | 0 | 0 | 0 | 0 |
| Life thrown away (cycles) | 31.6 | 41.6 | 51.1 | 60.1 | 76.5 | 90.3 |

**Closed loop, live system**: 6 engines for 1,000 cycles with seed 42.

| Twin mode | Unplanned failures | Maintenance actions | Avg true cycles left at maintenance |
|---|---|---|---|
| Alerts and derate only | 21 | 0 | – |
| **Full loop (derate + auto-maintain)** | **0** | 28 | 47.6 |

<p>
<img src="reports/rul_trajectory.png" width="49%" alt="RUL estimate over one unseen engine's life">
<img src="reports/policy_comparison.png" width="49%" alt="Policy comparison">
</p>

## Run it

Requires Python 3.10+ and numpy. matplotlib is optional and only used for the report plots.

```bash
pip install -r requirements.txt
python -m turbotwin all        # simulate data, train, evaluate (~20 s)
python -m turbotwin serve      # live dashboard at http://127.0.0.1:8050
python -m unittest discover -s tests
```

In the dashboard you can click an engine to see its RUL band against the simulator's truth (which the twin never sees). You can also derate it, send it to maintenance, or turn the automatic policies off and watch failures happen.

### Use the real NASA C-MAPSS data

The simulator writes files in the exact C-MAPSS layout, so the real data drops in. Download the *Turbofan Engine Degradation Simulation* dataset from the NASA Prognostics Data Repository, then run:

```bash
python -m turbotwin train --train path/to/train_FD001.txt
python -m turbotwin evaluate --test path/to/test_FD001.txt --rul path/to/RUL_FD001.txt
```

## Verification

Before submitting, run the checklist in [`docs/VERIFICATION_PROMPT.md`](docs/VERIFICATION_PROMPT.md). It covers:
- a fresh-clone build;
- reproducing every number in this README;
- a hard-coding audit;
- every button tested in a real browser;
- API hardening, accessibility and repository hygiene.

The latest run is in [`docs/VERIFICATION_REPORT.md`](docs/VERIFICATION_REPORT.md): 24 tests pass, the verdict is READY TO SUBMIT, and every value the dashboard shows comes from `/api/state` or `/api/report` rather than being typed in.

## Limitations and next steps

- The physical layer is a simulator. The next step is validating on real C-MAPSS FD001–FD004 and N-CMAPSS.
- Sensors reflect health only, so throttle changes the wear rate but not the readings. A fuller model would normalize readings by operating condition, as needed for FD002 and FD004.
- The 90% band covers 85% of cases. Conformal calibration would fix this.
- The model is a window MLP. LSTM, 1D-CNN or transformer models report lower RMSE on FD001 in the literature.

## References

- W. Kritzinger, M. Karner, G. Traar, J. Henjes, W. Sihn. *Digital Twin in manufacturing: A categorical literature review and classification.* IFAC-PapersOnLine 51(11), 1016–1022, 2018. doi:10.1016/j.ifacol.2018.08.474
- A. Saxena, K. Goebel, D. Simon, N. Eklund. *Damage propagation modeling for aircraft engine run-to-failure simulation.* Int. Conf. on Prognostics and Health Management (PHM08), 2008.
- E. Glaessgen, D. Stargel. *The digital twin paradigm for future NASA and U.S. Air Force vehicles.* AIAA SDM Conference, 2012.
- B. Lakshminarayanan, A. Pritzel, C. Blundell. *Simple and scalable predictive uncertainty estimation using deep ensembles.* NeurIPS, 2017.

## License

MIT
