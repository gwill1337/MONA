# What MONA considers an anomaly

MONA reports **episodes of resource pressure**. It looks for patterns in CPU
and RAM utilization that persist long enough to warrant investigation.
A signal means that a detector recognized a pattern. It does not establish
that an application is broken, that a machine is slow, or that an operator
should stop a process.

## How to interpret a graph

Use the recent level, duration, shape, recovery and available history together.
The following examples describe how to triage a pattern. They are not fixed
alert thresholds or guarantees that every example will be detected.

| Observed behavior | Working interpretation | What to check |
| --- | --- | --- |
| CPU briefly spikes and returns to its previous range | Usually normal variation | Does the high level persist or keep returning with little recovery? |
| A daily CPU job follows a familiar pattern and finishes | Plausibly expected work | Compare duration, peaks and recovery with earlier runs. |
| CPU jumps from 25% to 93% for 22 minutes | Sustained pressure worth inspecting | MONA Hybrid checks the previous half hour and similar runs even when Shape misses the step. |
| CPU stays close to 100% | Little remaining CPU capacity | Exact clipping can reduce the Shape score. MONA Hybrid also checks prolonged readings at the ceiling. |
| RAM stays at 70-75% or fluctuates around that range | The level alone is insufficient evidence | Look for a continuing rise or a persistent change from previous behavior. |
| RAM is usually high and repeatedly falls back after a rise | A recurring workload is plausible | Compare with usual recovery. A high plateau can still trigger a signal. |
| RAM rises in successive steps and stops recovering | Possible sustained allocation pressure | Check whether available headroom continues to shrink. A leak is only one possible explanation. |
| Samples disappear during a suspected event | Insufficient evidence | Check collection before interpreting the absence of alerts. |

A recurring failure can become familiar to a learned profile. An intended job
and an unintended loop can have identical CPU and RAM traces. With only these
two series MONA cannot distinguish intent, identify a process, measure queue
length, or tell which bytes belong to a cache. A user can confirm or dismiss
an operational problem using context outside the detector.

## What the running detector uses

[Collection](../../mona_core/tasks.py) records the two percentages when both
are available. CPU is derived from the one-minute rate of idle time averaged
over cores. Linux RAM uses one minus the ratio of available to total memory.
The Windows queries use free physical memory or an available-memory fallback
relative to physical memory. The two accounting methods can yield different
percentages. The detector has no separate cache measurement.

[Time alignment](../../mona_core/detectors/anomaly_core.py) maps observations to
30-second slots. The detector evaluates a rolling window of 120 slots
(one hour). Previous values can fill gaps for feature calculations. The
observation mask still distinguishes a measured value from a carried value.
A long gap can prevent a signal even if the last measured value was high.

[MONA Hybrid](../../mona_core/detectors/detection.py) evaluates base patterns
and longer-term context on the same 30-second timeline. The following
thresholds apply to individual decisions. No single percentage defines
an anomaly for every device.

### CPU before a profile applies — MONA Shape

- The current slot must be observed. Of the latest ten slots, at least eight
  must be observed and at least seven observed readings must reach 86%.
- The detector scores sustained pressure, noisy saturation, distributed rises
  and repeated rebounds. The pressure score uses a 12-minute window. It
  rewards time at or above 95% and penalizes readings at or above 99.99%.
  The rise path discounts the largest individual jump.
- The strongest path must clear approximately 1.112 for two consecutive
  evaluations. Additional checks consider the distribution of rises, dips
  and short-term variation. A large increase alone does not suffice.

### RAM before a profile applies — MONA Trend

- The usual candidate gate requires a current reading, a three-minute mean
  of at least 82% and eight observed slots out of ten. Repeated-step
  exceptions have their own coverage checks.
- High startup or held steps can supply evidence directly. A separate
  [pretrained classifier](../../models/ram_trend/README.md) looks at levels,
  variation, changes and local noise. The classifier path requires three
  consecutive strong margins.
- This evidence also needs distributed growth or a five-minute mean of at
  least 95.5%. The growth test compares six five-minute blocks and requires
  a final block mean of at least 86%. A slow rise over many hours can remain
  below the short-window tests.

### Once a profile applies — MONA Adaptive GB

Automatic profiling becomes eligible after seven complete days. With
insufficient observations the initial paths continue and training can be
retried. A valid active user-trained model can supply a profile for covered
devices from its switch time.

[Training](../../mona_core/detectors/boosting.py) fits separate CPU and RAM gradient
boosting classifiers on historical windows and synthetic perturbations.
At inference the detector combines the relevant classifier margin with
resource-specific pressure and shape checks. A time-of-day mask can suppress
habitual load, with exceptions for particular patterns. This is a profile
switch. The initial classifier weights are not gradually replaced per sample.

See the [ML pipeline](ml-pipeline.md) for profile storage, model selection
and training, and [worker code](../../mona_core/detectors/ml.py) for switch timing.

### Context before and after training

[Context](../../mona_core/detectors/context.py) uses the device's own
[rolling windows](../../mona_core/detectors/context_windows.py). It runs
even during the first week and stays active with a manual profile.
Reasons from these checks carry the **MONA Hybrid** name.

**CPU.** Context keeps every base CPU hit. It can add one signal to a run
that has no base CPU hit yet. The current reading must reach 86%. In the
last 12 minutes, at least 22 of 24 slots must be observed, 21 must reach
86% and the observed mean must reach 90%. MONA then looks for evidence
such as a rise of 15–30 percentage points relative to the preceding
half hour, sustained pressure over 45 minutes, or at least 20 readings
at 99.99% or above in the 12-minute window.

Similar jobs can delay a supplemental signal. MONA considers the previous
day's load and keeps up to seven days of qualifying runs with observed
recovery. A job that continues past its usual duration can still trigger.
An opening yesterday does not automatically exempt a matching job today.

**RAM.** When at least 24 prior observations are available and the reference
mean reaches 84%, MONA uses the following rules in place of the Trend or
Adaptive GB decision. The 84% value selects a rule set. It never opens an
episode by itself.

- Initially the reference is the available history in the preceding day.
  Only critical pressure qualifies. The observed mean must reach 98.5%
  over four minutes with at least seven of eight samples, or 97.6% over
  ten minutes with at least 17 of 20 samples.
- Once the 24-hour window ending one hour ago contains 360 observations,
  MONA uses that earlier window as its reference. Excluding the latest hour
  keeps a new rise out of the comparison. Critical pressure still qualifies.
  MONA also checks for a stable upward shift, smooth growth or repeated
  reversals that exceed the device's historical variation at high usage.
- For example, a steady 94% on a machine that normally runs at 94% lacks
  evidence of a shift. A stable 94% following a 90% baseline can qualify
  after 20 minutes with sufficient coverage and low variation.

## From signals to a stored episode

1. A **signal** is a positive decision for one resource at one slot.
2. Signals on either resource at most 15 slots (7 minutes 30 seconds) apart
   belong to one episode. The gap is measured from the latest hit. A CPU
   signal during a RAM episode can extend that episode without a new opening.
3. A new episode uses its first hit for the timestamp. Later hits update
   the last hit and can add reasons. A reason identifies the method, resource,
   pattern and five-minute mean. A model switch can occur inside an episode.
4. The stored score uses the largest five-minute mean among resources
   signaling at the opening, divided by 100 and rounded to four places.
   It is a utilization summary. A score of 0.98 does not mean a 98% chance
   of a fault.

## What an alert means

The opening metric supplies `timestamp`. The worker records `detected_at`
when it creates the row and advances `last_hit_at` on later confirmations.
Use the opening time to investigate the chart. The [alert rules](infrastructure.md#anomaly-alerts)
use detection and confirmation times. Two nearby openings can share one
alert. A closed alert means recent evidence expired or became unavailable.
Check fresh CPU and RAM readings before concluding the device recovered.

## Reading benchmark claims

A synthetic injection records an intended change to a control trace.
Existing load or missing observations can conceal some or all of that change.
Keep the following questions separate when evaluating a detector.

- Did the resource signal at all?
- Did that signal open a new episode or extend an existing one?
- Would the control have opened an episode without the injection?
- How many openings occurred during normal control time?

A control opening later in the same trial can disqualify an earlier detection
under a strict paired benchmark. That outcome describes the scoring rule.
It does not erase the earlier signal. Always report the credit rule, the
duration of control exposure and the distinction between synthetic labels
and confirmed incidents.
