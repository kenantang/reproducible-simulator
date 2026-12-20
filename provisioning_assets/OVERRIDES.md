# Modifications to Upstream Code

This document describes every difference between the provisioned simulator and upstream Tidepool code.
Use it to see how the provisioned simulator behaves differently from upstream, and to check whether those
differences still apply when a pin changes.

The provisioned `data-science-simulator` is upstream's own code. Two patches change it, neither of which
affects simulation results. Everything the preset projects need beyond upstream's defaults is configured
by the projects themselves, in
[`preset_validation/project/loop_config.py`](preset_validation/project/loop_config.py), rather than by
editing the simulator.

This replaced an earlier arrangement in which whole upstream files were overwritten at provisioning time.
Upstream has since absorbed most of what those files did, including the physical-activity model, the
patient heart-rate plumbing, the carb-timeline fix, initial insulin on board from the patient's basal
rate, and the fixed patient behaviour. Overwriting files also discarded upstream changes silently; a
patch fails loudly instead.

| Mechanism | Location | Applied by |
| --- | --- | --- |
| Swift patches | [`patches/`](patches/) | `patch_swift_sources` in [`scripts/provision.sh`](../scripts/provision.sh) |
| Simulator patches | [`patches/`](patches/) | `patch_simulator_sources` in [`scripts/provision.sh`](../scripts/provision.sh) |
| Project configuration | [`preset_validation/project/loop_config.py`](preset_validation/project/loop_config.py) | the preset projects themselves, at runtime |

## Upstream Baselines

| Package | Installed from | Baseline |
| --- | --- | --- |
| `data-science-simulator` | Cloned by `provision.sh` | [`26eaf030`](https://github.com/tidepool-org/data-science-simulator/tree/26eaf03037c7e3038da223affaff1e3be7fd9842) (pinned) |
| `tidepool-data-science-models` | `conda-environment-swift.yml` | [`5513c052`](https://github.com/tidepool-org/data-science-models/tree/5513c05291439a26d96b3793d8d300f8a484b7fd) (pinned by patch; see below) |
| `LoopAlgorithmToPython` | Cloned by `provision.sh` | [`d555ca70`](https://github.com/tidepool-org/LoopAlgorithmToPython/tree/d555ca707dab46b42c9485a3925e263bb09e021a) (pinned) |
| `LoopAlgorithm` | Cloned by `provision.sh` | [`7d33682c`](https://github.com/tidepool-org/LoopAlgorithm/tree/7d33682ce4d3f9c9e4826c45bdefb056d500fb7e) (pinned) |

> **Note:** upstream installs `tidepool-data-science-models` from the branch `sf/incorporate_pa`, which
> `patient.py` needs for its physical-activity parameters. A patch pins that to a commit, so the same
> instructions produce the same environment on any day. That branch is not based on the package's `main`:
> it forks from `9ae54a34` and does not contain `main`'s five later commits. Pinning freezes that state
> rather than causing it. If upstream deletes the branch, its commit may become unfetchable, and the
> package would then have to be vendored or forked.

## Patches

Each patch file begins with a full explanation of why it is needed. If a pin is bumped and a patch no
longer applies, provisioning stops with an error naming the patch.

| Patch | Purpose |
| --- | --- |
| [`LoopAlgorithmToPython-loop-quantity-port.patch`](patches/LoopAlgorithmToPython-loop-quantity-port.patch) | Ports the bridge from HealthKit types (`HKQuantity`/`HKUnit`) to the `LoopQuantity`/`LoopUnit` types the pinned `LoopAlgorithm` uses. |
| [`LoopAlgorithm-linux-swift5-language-mode.patch`](patches/LoopAlgorithm-linux-swift5-language-mode.patch) | Builds `LoopAlgorithm` in Swift 5 language mode on Linux, where Swift 6 strict concurrency rejects its use of `DispatchQueue.concurrentPerform`. Linux only. |
| [`data-science-simulator-debug-artifacts-opt-in.patch`](patches/data-science-simulator-debug-artifacts-opt-in.patch) | Makes two unconditional debugging outputs opt-in: the per-step Loop input/output JSON files, and the per-child DEBUG log file. See below. |
| [`data-science-simulator-pin-data-science-models.patch`](patches/data-science-simulator-pin-data-science-models.patch) | Pins `tidepool-data-science-models` to a commit instead of a branch. |

Neither simulator patch changes simulation results.

The debug-artifacts patch matters at the scale these projects run. `SwiftLoopController` wrote two JSON
files per 5-minute step, falling back to the current working directory: about 5.4 million files for a
32,000-simulation run, with parallel slices overwriting each other. Separately, `Simulation.run`
configured a DEBUG log per child process under a hardcoded `~/data/simulator/logs` that it did not
create; with that directory absent every child died before returning its result, and `run_simulations`
blocked forever with no error reported.

## Project Configuration

`loop_config.py` sits beside the preset projects and is imported by both of them. It holds everything
these projects need that upstream does not do by default. Nothing here modifies the simulator.

### Controller settings (`build_controller_config`)

| Setting | Value | Upstream default |
| --- | --- | --- |
| `model` | the project's insulin type, default `novolog` | `novolog` |
| `partial_application_factor` | `0.4`, so automatic bolus is on | effectively `0.0`: upstream's canonical settings list this key twice and the later `0.0` wins, so automatic bolus is off |

### Loop inputs (`PresetSwiftLoopController`)

This subclass edits the input dictionary `SwiftLoopController.prepare_inputs` builds. Every key it
touches is checked first, so an upstream rename stops the run rather than quietly changing Loop's inputs.

| Change | Why |
| --- | --- |
| **Emulation.** Sets `emulation`, and for `loop-1.0` forces `recommendationType = 'tempBasal'`. | Reproduces deployed Tidepool Loop 1.0, which did not deliver automatic boluses. Upstream has no such setting. |
| **Per-dose insulin type.** Tags every dose in the history with `recommendationInsulinType`. | Dose sizing and the insulin-on-board forecast then use the same insulin curve. |
| **Target override.** While `pump_config.target_override` is active, replaces the target with a single segment covering the forecast horizon (6 h 10 min). | LoopAlgorithm picks each forecast point's target from the latest segment starting at or before it, and ignores `endDate`. Without this, forecast points after the activity window would use the default target, and Loop would correct toward it during the activity. |

### Heart-rate trace (`build_heart_rate_trace`)

Covers exactly the activity's duration, on a 10-second grid. Upstream's `get_heartrate_trace` builds a
5-minute grid and runs one step past the end of the activity. Upstream's `HeartRateTrace` returns the
latest value at or before the requested time, so on the 5-minute simulation grid this gives the
activity's heart rate during the activity and 0 outside it.

## Validation Switches

These reproduce results produced before upstream changed its behaviour, so that a comparison against
older reference data isolates other changes. All three default to upstream's current behaviour and
change nothing unless set.

| Environment variable | Default | Set to reproduce older results |
| --- | --- | --- |
| `PRESET_INCLUDE_POSITIVE_VELOCITY_AND_RC` | unset: upstream's per-mode choice, `False` under automatic bolus | `1` |
| `PRESET_POPULATE_PUMP_HISTORY` | `1`: the controller backfills pre-Loop basal history | `0` |
| `PRESET_RECORD_SCHEDULED_BASAL` | `1`: the pump records its own scheduled basal each update | `0` |

The last two are the two halves of upstream's fix for empty insulin on board at t=0
(`acb01896`). Both must be off to reproduce pre-fix results. With the backfill on, the pump recording
makes no difference in these projects, because Loop sets a temp basal at essentially every step once it
is running and those were always recorded; it only adds anything during the pre-Loop run-in, which the
backfill already covers.
