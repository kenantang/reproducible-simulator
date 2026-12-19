# Provisioning Assets

This directory contains the patches applied to the pinned upstream repositories during provisioning, and the project files installed into the provisioned simulator. [OVERRIDES.md](OVERRIDES.md) describes every difference from upstream.

## Layout

```text
patches/
  LoopAlgorithm-linux-swift5-language-mode.patch
  LoopAlgorithmToPython-loop-quantity-port.patch
  data-science-simulator-debug-artifacts-opt-in.patch
  data-science-simulator-pin-data-science-models.patch
preset_validation/
  project/
    t1dexi_preset_validation.py
    loop_config.py
    param_values.py
    tidepool_helmsley_preset_virtual_patients.csv
  reference/
    README.md
    t1dexi_preset_validation_reference.zip  # downloaded separately, not tracked
preset_intervention_comparison/
  project/
    preset_intervention_comparison.py
```

`scripts/provision.sh` applies `patches/` to the pinned checkouts, then copies the four `preset_validation/project/` files listed above into:

```text
workspace/data-science-simulator/tidepool_data_science_simulator/projects/presets/
```

and `preset_intervention_comparison.py` into:

```text
workspace/data-science-simulator/tidepool_data_science_simulator/projects/preset_intervention_comparison/
```

Only the listed files are copied. Other files added to these project directories are not installed until `provision.sh` copies them.

`loop_config.py` holds everything the projects need beyond upstream's defaults, and both projects import
it. The simulator itself is not modified. It provides:

- `build_controller_config`: controller settings, including the insulin type (upstream's `model` setting, default `novolog`) and the automatic bolus factor.
- `PresetSwiftLoopController`: adds `emulation` (with `loop-1.0` also switching to temp-basal-only dosing, as Tidepool Loop 1.0 did), tags every dose in the history with the insulin type, and applies `pump_config.target_override` of `(start, end, lower, upper)`. While a decision time falls in `[start, end)`, Loop receives that range as its only target segment, so the whole forecast is corrected to the override target instead of each forecast point's scheduled target.
- `build_heart_rate_trace`: the activity's heart-rate trace.
- `NoScheduledBasalRecordingPump`: used only to reproduce results from before upstream's initial-IOB fix.

The preset intervention comparison passes its arm's emulation and insulin type through the simulation
builder, so the t=0 recommendation also uses them. See the top-level README for the comparison's arms and
output layout, and OVERRIDES.md for the validation switches.

The preset script runs all three noise conditions (`nonoise`, `samplenoise`, `fullnoise`) by default. Set `PRESET_NOISE_CONDITIONS` to a comma-separated subset (for example `PRESET_NOISE_CONDITIONS=nonoise`) to run only some of them.

## Reference Zip

The reference output archive is intentionally ignored by Git:

```text
preset_validation/reference/t1dexi_preset_validation_reference.zip
```

Download the zip from the project shared artifact location and place it at that exact path before running `scripts/compare_preset_reference.py`.

Expected reference zip details:

```text
size:   1002923555 bytes
sha256: 74ba072d92dc9988942e6d7b4feb422ece9531031de6375d292260bce80a79cb
```
