# MONA Hybrid benchmarks

## 1. Homepage comparison

**How often does MONA catch sustained CPU and RAM pressure?**

On ordinary synthetic workloads, MONA Hybrid v1.1 detected **80.32% of CPU incidents** and **82.84% of RAM incidents**, with **4.77 false openings per device-week**. On servers with high background memory use, it reduced false openings from **86.19 to 2.29 per device-week** compared with v1.0.

### Ordinary workloads

| Detector | CPU recall ↑ | RAM recall ↑ | FP/device-week ↓ |
| --- | ---: | ---: | ---: |
| **MONA Hybrid v1.1** | **80.32%** | **82.84%** | **4.77** |
| MONA Hybrid v1.0 | 39.73% | 83.63% | 3.07 |
| Robust Stats | 25.52% | 8.93% | 0.51 |
| Fixed Rules | 11.53% | 95.14% | 2.48 |
| MONA ML · Isolation Forest † | ≈60.4% | ≈57.5% | ≈75.0 |

**Chart caption.** Synthetic benchmark · 112 devices · 14 days · 4,704 paired incidents · 224 device-weeks of normal activity. Higher recall and fewer false openings are better.

**† Historical estimate.** MONA ML figures come from the earlier landing page, which used a different workload generator and estimated false openings from sampled intervals. They are included for historical context only. No new Isolation Forest run was performed. Display this row separately with a visible “Historical” badge and exclude it from rankings, averages and improvement claims. The chart caption describes the first four rows.

### Server workloads

| Detector | CPU recall ↑ | RAM recall ↑ | FP/device-week ↓ |
| --- | ---: | ---: | ---: |
| **MONA Hybrid v1.1** | **76.93%** | **60.27%** | **2.29** |
| MONA Hybrid v1.0 | 27.94% | 27.88% | 86.19 |
| Robust Stats | 29.50% | 5.61% | 0.25 |
| Fixed Rules | 7.85% | 33.38% | 76.06 |
| MONA ML · Isolation Forest | — | — | — |

**Chart caption.** A separate synthetic fleet of 112 devices with high typical RAM use, variable CPU load and gaps in collection. Same trial counts and scoring. No comparable server estimate exists for MONA ML.

**Chart layout.** Use an Ordinary / Server switch. Put CPU and RAM recall on a shared 0–100% scale. Show FP/device-week in a separate numeric column or chart with its own axis. Keep two decimals for small rates. A dash means unmeasured. Never render it as zero.

**Tooltips**

- **CPU recall** — Share of injected CPU incidents that opened a qualifying CPU episode.
- **RAM recall** — Share of injected RAM incidents that opened a qualifying RAM episode.
- **FP/device-week** — New CPU or RAM episodes on simulated normal activity per device over seven days. A joint episode counts once.

**Read the trade-off.** On ordinary workloads, Fixed Rules caught the most RAM incidents but missed nearly nine in ten CPU incidents. Robust Stats opened the fewest false episodes, with low RAM recall. Compared with v1.0, v1.1 gained 40.59 percentage points of ordinary CPU recall at a cost of 1.70 additional weekly openings and 0.79 points of RAM recall. On servers, v1.1 improved both recall measures and reduced false openings by 97.35%.

## 2. MONA Hybrid across versions and experiments

The version labels distinguish two detector designs within MONA. **v1.0** is the internal baseline before Context. **v1.1** is the current design with Context. The research numbers below identify experiments, not product releases.

### Before and after automatic training

These are the two halves of the homepage benchmark. Each week covers 112 devices, 1,344 CPU trials, 1,008 RAM trials and 112 device-weeks per fleet. Week one pairs MONA Shape for CPU with MONA Trend for RAM. Week two uses separate MONA Adaptive GB classifiers. Context runs throughout v1.1.

| Fleet | Design | Days | CPU recall | RAM recall | Joint FP/device-week |
| --- | --- | --- | ---: | ---: | ---: |
| Ordinary | v1.0 · Shape + Trend | 1–7 | 39.81% | 86.31% | 4.01 |
| Ordinary | v1.0 · Adaptive GB | 8–14 | 39.66% | 80.95% | 2.13 |
| Ordinary | v1.1 · Shape + Trend + Context | 1–7 | 81.92% | 85.81% | 5.81 |
| Ordinary | v1.1 · Adaptive GB + Context | 8–14 | 78.72% | 79.86% | 3.72 |
| Server | v1.0 · Shape + Trend | 1–7 | 21.95% | 28.08% | 109.47 |
| Server | v1.0 · Adaptive GB | 8–14 | 33.93% | 27.68% | 62.90 |
| Server | v1.1 · Shape + Trend + Context | 1–7 | 76.26% | 58.73% | 2.45 |
| Server | v1.1 · Adaptive GB + Context | 8–14 | 77.60% | 61.81% | 2.13 |

The workload changes between weeks. Comparing the two rows for the same week isolates the design change more closely. To measure the effect of training itself, compare profiles on identical week-two inputs below.

### What Adaptive GB contributes

Study 4.17 replayed the same second week through five designs. Each cell gives **CPU recall % / RAM recall % / joint FP per device-week**. Each ordinary and server fleet had 32 devices, 384 CPU trials and 288 RAM trials. The irregular-job fleet had 16 servers and 192 general CPU trials. RAM still contributed to false openings there.

| Design on days 8–14 | Ordinary | Server | Server with irregular jobs |
| --- | --- | --- | --- |
| Shape + Trend throughout | 39.32 / 86.81 / 4.47 | 21.61 / 30.21 / 100.12 | 23.44 / — / 104.75 |
| Adaptive GB without Context | 38.54 / 80.21 / 1.72 | 32.29 / 28.47 / 57.22 | 29.17 / — / 64.06 |
| Adaptive GB + selected Context checks | 78.91 / 79.17 / 5.88 | 74.48 / 30.56 / 0.47 | 80.21 / — / 6.94 |
| Shape + Trend + Context throughout | 79.95 / 86.11 / 5.56 | 75.78 / 61.46 / 1.81 | 76.04 / — / 4.75 |
| **Adaptive GB + full Context** | **76.56 / 79.51 / 3.34** | **74.22 / 61.46 / 1.81** | **73.44 / — / 4.75** |

Keeping Adaptive GB reduced ordinary false openings from 5.56 to 3.34 at the cost of some recall. The experimental subset added CPU checks without matching previous jobs. On high-background RAM it usually required agreement with Adaptive GB. It missed 89 additional server RAM incidents out of 288 compared with full Context.

### Experimental designs

Use separate panels for each study. The studies used different random seeds, workloads or scoring periods. Compare variants **within** a study. Values below follow the same CPU / RAM / joint FP convention.

| Study | Design | Ordinary | Server |
| --- | --- | --- | --- |
| 3.2–3.4 | Baseline | 40.51 / 83.18 / 3.08 | 27.90 / 27.68 / 86.59 |
| 3.2–3.4 | Personal L0 | 48.10 / 93.60 / 5.27 | 42.82 / 29.56 / 4.99 |
| Early stage 4 | Baseline | 39.66 / 84.33 / 2.96 | 26.97 / 29.32 / 86.20 |
| Early stage 4 | Saturation | 41.37 / 84.08 / 3.58 | 27.75 / 29.32 / 86.20 |
| Early stage 4 | Focused | 47.66 / 92.21 / 4.70 | 41.78 / 27.73 / 3.70 |
| 4.9 | Baseline | 39.25 / 84.28 / 2.99 | 27.86 / 26.19 / 84.17 |
| 4.9 | Novel | 75.33 / 83.78 / 3.87 | 51.23 / 26.19 / 84.17 |
| 4.13–4.15 | Baseline | 40.36 / 85.22 / 2.71 | 28.94 / 27.58 / 85.92 |
| 4.13–4.15 | Combined CPU | 80.47 / 84.08 / 4.39 | 54.76 / 27.58 / 85.92 |
| 4.13–4.15 | Context prototype | 80.47 / 84.08 / 4.39 | 76.12 / 59.77 / 2.44 |
| 4.16 | Context | 80.32 / 82.84 / 4.77 | 76.93 / 60.27 / 2.29 |
| 4.16 | Context with narrower RAM confirmation | 80.32 / 82.84 / 4.78 | 76.93 / 60.27 / 2.25 |

The 4.15 prototype was called “Robust” in study notes. It became MONA Hybrid Context. **Robust Stats** in the homepage table is a different detector.

### CPU experiments on irregular jobs

These studies counted **CPU-only** false openings, including CPU activity during RAM episodes. Each cell is **strict CPU recall % / CPU FP per device-week**. Clock and Bundle simulated which evidence would warrant an alert. No messages were sent. The current detector records episodes directly.

| Study | Variant | Ordinary | Random daily jobs | Server with random jobs |
| --- | --- | --- | --- | --- |
| 4.10 | Novel | 76.56 / 3.07 | 77.60 / 6.23 | 49.09 / 5.38 |
| 4.10 | Similar | 76.56 / 3.07 | 75.00 / 2.73 | 48.05 / 2.59 |
| 4.11 | Baseline | 39.99 / 2.20 | 38.28 / 0.02 | 25.26 / 0.02 |
| 4.11 | Novel | 76.04 / 3.12 | 76.95 / 6.19 | 46.35 / 5.25 |
| 4.11 | Similar | 76.04 / 3.13 | 75.39 / 2.80 | 45.44 / 2.63 |
| 4.11 | Guard | 76.26 / 3.30 | 75.52 / 2.80 | 45.44 / 2.63 |
| 4.11 | Unfiltered records | 77.57 / 4.94 | 79.69 / 7.02 | 48.57 / 5.86 |
| 4.11 | Clock | 76.30 / 3.30 | 76.82 / 2.98 | 45.96 / 2.73 |
| 4.11 | Bundle | 76.45 / 3.46 | 76.82 / 2.98 | 45.96 / 2.73 |
| 4.12 | Clock | 76.79 / 3.19 | 75.39 / 3.06 | 47.79 / 2.88 |
| 4.12 | Relative | 81.06 / — | 76.56 / — | 51.30 / — |
| 4.12 | Combined | 80.84 / 3.66 | 76.30 / 3.06 | 51.17 / 2.98 |

Novel checked sustained changes against yesterday. Similar compared recovered jobs even when they ran at different times. Guard allowed a familiar job to overrun its normal duration before escalating. Clock checked unexpectedly frequent repeats. Bundle limited repeated escalation. Combined brought together relative rises, long pressure, clipping and recovery. In the 4.12 control with legitimate 90-minute jobs, CPU openings fell from 5.94 with Clock to 0.89 with Combined.

## 3. How MONA Hybrid v1.1 works

MONA sees two time series per device, CPU and RAM utilization. It looks for sustained pressure, changes from the device's usual behavior and signs of recovery. An episode is evidence to investigate. CPU and RAM alone cannot identify a process, distinguish cached data from a leak, or establish whether a job was intentional.

```mermaid
flowchart TD
    E[Device exporters] --> P[Device Prometheus]
    P --> C[Collection worker]
    C --> M[(Paired CPU and RAM readings)]
    M --> W[30-second grid and observation mask]
    W --> D{Applicable device profile?}
    D -->|No| I[MONA Shape for CPU and MONA Trend for RAM]
    D -->|Yes| G[MONA Adaptive GB per resource]
    I --> H[Context]
    G --> H
    H --> U[CPU base hits plus sustained pressure checks]
    H --> R[RAM base decision or high-background checks]
    U --> J[Joint episode timeline per device]
    R --> J
    J --> S[(Episodes and checkpoints)]
    S -->|Resume| W
    S --> A[Dashboard and MCP]
    S --> F[FastAPI metrics]
    F --> Q[Cluster Prometheus]
    Q --> T[Alertmanager receivers]
```

### Collection and time alignment

Celery Beat schedules collection and detection independently every 30 seconds. The collector queries CPU and RAM at the same instant and stores a pair when the active target is up and both values are available. CPU comes from the one-minute idle-time rate averaged across cores. Memory accounting depends on the exporter.

The worker aligns readings to 30-second slots. A measured zero is valid. Previous values can fill gaps for feature calculations, but an observation mask preserves the gaps. Missing samples cannot open episodes. Base features use overlapping one-hour windows of 120 slots. Context also tracks longer history.

### Base decisions before personalization

**MONA Shape · CPU.** A candidate needs a current reading, at least eight observed slots in the last ten and seven readings at or above 86%. Shape scores sustained pressure, noisy saturation, distributed rises and repeated rebounds. It checks two consecutive scores and examines short-term variation, dips and the distribution of rises. A single large jump contributes little to the distributed-rise path. Exact clipping can lower the plateau score.

**MONA Trend · RAM.** This path combines held steps and high startup usage with a bundled pretrained tree classifier. The classifier evaluates level, variation, changes and noise. Its usual candidate gate requires a three-minute mean of at least 82% and eight of ten readings. Repeated steps have separate coverage checks. The classifier needs three consecutive strong margins. Step or classifier evidence also needs distributed growth across five-minute blocks or a five-minute mean of at least 95.5%.

### Personalization with MONA Adaptive GB

- **Auto.** After seven full days of retained history, MONA tries to train one CPU classifier and one RAM classifier for the device. If coverage is insufficient, the initial methods continue and the worker can retry on a later device day using a trailing week. A successful profile is reused. There is no automatic weekly replacement.
- **Manual.** An operator can select 1.5–168 recent hours, with 24 hours as the default. Training excludes five minutes on either side of recorded openings and contiguous high usage around them. An active manual profile takes precedence for covered devices and can apply before day eight. Other devices continue in Auto.
- **Training.** Each device needs at least 179 usable readings and 60 overlapping one-hour windows containing at least 108 observed slots each. Each classifier learns from 240 historical examples and 240 simulated pressure examples using 32 depth-two boosting stages. The automatic path can learn repeated faults as normal because it does not exclude recorded openings.
- **Scoring.** The device profile replaces the base scorers at its switch time. Adaptive GB combines model margins with pressure, shape and growth tests. Recurring high activity on at least three days within a 45-minute time-of-day tolerance can suppress a signal, with exceptions for extreme patterns. The base RAM path requires model evidence plus distributed growth or a five-minute mean of at least 98%.

### Context on CPU

Context preserves every base CPU hit. It can add one signal to a high-load run that has not already produced a CPU hit. It operates before and after profile activation.

1. **Check coverage and pressure.** The latest reading must reach 86%. Across 12 minutes, at least 22 of 24 slots must be present, at least 21 must reach 86%, and the observed average must reach 90%.
2. **Look for a shift, sustained load or clipping.** Compare the 12-minute mean with the preceding 30 minutes when at least 48 of 60 reference slots are available. The required rise is 55% of unused CPU capacity, bounded to 15–30 percentage points. A separate path checks a 45-minute mean of at least 92% with 81 observations and 77 high readings. Another checks for at least 20 readings at or above 99.99% in 12 minutes.
3. **Compare prior runs.** MONA tracks similar levels, variation, starting load, timing and duration. It checks yesterday's activity and retains up to seven days of qualifying runs after observing recovery. A prior anomaly label alone never marks the next occurrence as safe.
4. **Allow for overruns.** Familiar jobs can defer an extra signal. Unexpected repetition, longer duration or extreme pressure can restore it. A daily task that ends on schedule and one that keeps running can therefore produce different decisions.

### Context on RAM

At least 24 prior observations and a reference mean of 84% or above select the high-background path. This replaces the base RAM decision in either mode. **84% is a routing threshold.** A server sitting steadily at 90% does not qualify from that fact alone.

| Evidence | What MONA checks |
| --- | --- |
| Critical pressure | Four-minute mean ≥98.5% with 7/8 readings, or ten-minute mean ≥97.6% with 17/20 readings |
| Stable upward shift | Twenty-minute mean ≥93%, at least 1.5 points above baseline, standard deviation ≤0.25 and adequate coverage |
| Smooth growth | Ten-minute mean ≥93% with sustained positive drift and low short-term variation |
| Repeated reversals | Ten-minute mean ≥93.5%, repeated large changes of direction and variation above the device's historical high-load noise |

Initially the available preceding day supplies the baseline and only critical pressure qualifies on this path. Once the 24-hour window ending one hour earlier has at least 360 observations, it becomes the reference and the other checks become available. This keeps a recent rise out of its own comparison. Below the high-background gate, MONA uses Trend or Adaptive GB.

### Episodes, persistence and delivery

Signals on either resource up to 15 slots apart extend one device episode. Each hit restarts the 7.5-minute merge interval. The first hit sets the opening time, readings and score. Later hits update the last confirmation and can add reasons. The score is the largest five-minute mean among triggering resources at opening divided by 100. A score of 0.98 describes utilization and gives no probability of failure.

PostgreSQL stores one checkpoint per device with a cursor, recent observations, recovery history and profile switch time. The worker validates its checksum and restores up to 3,100 slots. It commits state and episode changes together. Late or corrected ORM readings invalidate affected histories. Replays preserve the publication boundary so historical activity can inform future decisions without generating a backlog of openings. A reused device name starts a new history.

The dashboard and MCP expose recorded episodes. On Kubernetes, cluster Prometheus scrapes FastAPI every 15 seconds. A detection within three minutes or confirmation within eight minutes keeps the device visible. The rule groups replicas by device and keeps firing for one minute after the expression stops matching. Reasons and five-minute means appear in shared alert annotations. Nearby openings may share an alert. A closed alert does not prove recovery. **Benchmark FP counts episodes, regardless of how many messages Alertmanager delivers.**

## 4. Benchmark methodology and supporting data

### Matched controls

Each main fleet contains 112 devices over 14 days at 30-second intervals. Ordinary devices split evenly between interactive and batch workloads. Server devices have persistently high RAM use, correlated variation and clustered gaps. Observed coverage was 97.50% and 90.10%, respectively. These are labeled simulations. No unlabeled real traces contribute to the accuracy figures.

Each device has 24 CPU and 18 RAM trials. Each week includes three repetitions per incident family, one in each target band of 91–94%, 94–97% and 97–100% before noise and clipping. CPU trials last 12–50 minutes and RAM trials last 20–90 minutes. Simulated demand can raise utilization but cannot lower the original load. Actual peaks and changes can differ from targets.

Each branch starts from the matching unmodified history and preserves missing readings. It changes one resource. Branches never train the next trial. All background jobs count as normal by construction, including legitimate saturation.

**Strict recall** = credited incidents / all injected incidents. Credit requires a new joint episode during the trial with the injected resource present at opening. Any opening on the matched control during the trial vetoes credit, even on the other resource. Extending an earlier episode earns no credit. Unchanged and missing trials remain in the denominator.

**FP/device-week** = joint control openings / elapsed device-weeks. Each main fleet contributes 224 device-weeks. Injected branches add no control exposure. Delays run from injection onset to the first credited opening among detected trials only. They exclude collection, queueing and message delivery.

### Counts behind the homepage

| Fleet | Detector | CPU hits / 2,688 | RAM hits / 2,016 | Control openings / 224 device-weeks |
| --- | --- | ---: | ---: | ---: |
| Ordinary | MONA Hybrid v1.1 | 2,159 | 1,670 | 1,068 |
| Ordinary | MONA Hybrid v1.0 | 1,068 | 1,686 | 687 |
| Ordinary | Robust Stats | 686 | 180 | 114 |
| Ordinary | Fixed Rules | 310 | 1,918 | 555 |
| Server | MONA Hybrid v1.1 | 2,068 | 1,215 | 512 |
| Server | MONA Hybrid v1.0 | 751 | 562 | 19,306 |
| Server | Robust Stats | 793 | 113 | 57 |
| Server | Fixed Rules | 211 | 673 | 17,037 |

Fixed Rules uses predefined pressure, step and growth tests with confirmation. Robust Stats combines statistical features, recurrence checks and a frozen CPU onset classifier. These are MONA benchmark implementations. The figures do not describe all threshold-based or statistical detectors.

### Which incidents are harder?

| v1.1 incident family | Ordinary recall | Server recall |
| --- | ---: | ---: |
| Steady CPU | 93.60% | 89.73% |
| Noisy CPU | 94.05% | 90.18% |
| Gradual CPU rise | 67.86% | 67.41% |
| Intermittent CPU | 65.77% | 60.42% |
| RAM step | 57.59% | 65.03% |
| Smooth RAM growth | 96.58% | 58.48% |
| Variable RAM growth | 94.35% | 57.29% |

Each row covers 672 trials per fleet. A short step can end before confirmation. On a server already using most of its memory, little headroom remains for a visible increase.

### Delay and variation between devices

| v1.1 fleet | CPU delay p50 / p95, min | RAM delay p50 / p95, min | Mean FP/week | Device p95 FP/week |
| --- | ---: | ---: | ---: | ---: |
| Ordinary | 11.5 / 32.5 | 30 / 60.5 | 4.77 | 7.50 |
| Server | 11.5 / 33 | 19.5 / 59.65 | 2.29 | 5.72 |

On ordinary workloads, 32 of 112 devices exceeded five weekly openings. On servers, 5 of 112 exceeded six. An additional test with 32 servers running irregular legitimate CPU jobs yielded 68.36% CPU recall and 4.91 joint FP/week. Seven of those servers exceeded six openings per week. That test had 768 general CPU trials and no RAM injections. It excluded 288 targeted probes from general recall.

### How much did the design change?

Paired changes from v1.0 to v1.1 with 95% percentile intervals from 3,000 whole-device bootstrap resamples. Recall differences are in percentage points. Negative FP differences mean fewer openings.

| Fleet | CPU recall change | RAM recall change | FP/device-week change |
| --- | ---: | ---: | ---: |
| Ordinary | +40.59 [39.17, 42.00] | −0.79 [−1.19, −0.45] | +1.70 [1.54, 1.87] |
| Server | +49.00 [47.36, 50.52] | +32.39 [30.21, 34.62] | −83.90 [−86.00, −81.86] |

**Why strict recall can improve while raw signals fall.** Server RAM produced a signal somewhere in 64.78% of v1.0 trials and 61.71% of v1.1 trials. Strict recall rose from 27.88% to 60.27% because far fewer ordinary RAM episodes were already open or appeared in the matched control. This also freed CPU incidents to open their own episodes. A raw signal, a new episode and a delivered message answer different questions.

### Evidence and reproducibility

- The main comparison uses study 4.16, holdout seed 41673 for both main fleets and 41602 for irregular server jobs. The frozen v1.0 masks and v1.1 results share the same inputs. Fixed Rules and Robust Stats were replayed afterward against the same hash-checked synthetic inputs. The archived MONA ML estimate is excluded from this protocol.
- Production replay matched the frozen Context reference across 256 controls and 10,464 intervention branches, including the 288 probes. Study 4.18 checked restart behavior separately. Its 64 controls and fixtures and 150 intervention branches showed no differences in signal cells or episode openings. These checks establish agreement on the tested inputs.
- The [public benchmark runner](../benchmarks/README.md) provides a separate synthetic check. Run `uv run --no-sync python -m benchmarks.run --suite quality` from the project root with development dependencies installed. Its ordinary generator differs in CPU smoothing, target sampling and burst timing. Its `initial` mode still includes Context. Matching the seed alone cannot reproduce the homepage numbers.
- Exact reproduction requires the local ordinary and server generators from studies 3.2.1 and 3.2.2, the frozen 4.16 inputs and the reference detectors. The research suite applies demand to 15-second CPU increments before calculating utilization and balances the three target bands. Publish these fixtures or a versioned benchmark package before advertising one-command reproduction.
- Implementation references include [decision rules](architecture/anomalies.md), [profiles and recovery](architecture/ml-pipeline.md), [Prometheus delivery](architecture/infrastructure.md#anomaly-alerts) and [paired replay](../benchmarks/replay.py).

These experiments measure injected resource pressure under specific assumptions. They do not establish production accuracy, customer incident rates or a guaranteed weekly alert budget.
