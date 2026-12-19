"""Loop configuration for the preset projects.

The provisioned `data-science-simulator` checkout is upstream's own code, apart
from two provisioning patches that do not change simulation behaviour. Everything
these projects need beyond upstream's defaults is set up here and passed in:

* controller settings, including the insulin model and the automatic bolus factor
* Loop 1.0 emulation, which upstream does not have
* a correction target that covers the whole forecast while an override is active
* the insulin type tagged on every dose in the history
* the heart-rate trace grid

Keeping these here, rather than editing the simulator, means an upstream bump
only has to be checked against this file.

`prepare_inputs` edits the dict upstream builds. Every key it touches is checked
first: if an upstream rename removes one, the run stops instead of quietly
sending different inputs to Loop.
"""

import datetime
from datetime import timedelta

from tidepool_data_science_simulator.makedata.make_controller import (
    get_canonical_controller_config,
)
from tidepool_data_science_simulator.models.measures import HeartRateTrace
from tidepool_data_science_simulator.models.pump import ContinuousInsulinPump
from tidepool_data_science_simulator.models.swift_controller import SwiftLoopController

# novolog insulin action duration plus Loop's delay. One target segment this long
# covers every point LoopAlgorithm forecasts.
FORECAST_HORIZON = datetime.timedelta(hours=6, minutes=10)

# The heart-rate trace is built on this grid. The patient model reads it at each
# 5-minute simulation step, so any divisor of 5 minutes gives the same result.
HR_TRACE_INTERVAL_SECONDS = 10

DATE_FORMAT = r'%Y-%m-%dT%H:%M:%SZ'

DEFAULT_INSULIN_TYPE = 'novolog'
DEFAULT_PARTIAL_APPLICATION_FACTOR = 0.4


def build_controller_config(
    t0,
    insulin_type=DEFAULT_INSULIN_TYPE,
    partial_application_factor=DEFAULT_PARTIAL_APPLICATION_FACTOR,
    include_positive_velocity_and_rc=None,
    extra_settings=None,
):
    """Controller settings for the preset projects.

    Parameters
    ----------
    insulin_type: str
        LoopAlgorithm insulin model, sent as `recommendationInsulinType` and
        tagged on every dose in the history. Upstream reads it from `model`.
    partial_application_factor: float or None
        Automatic bolus application factor. A truthy value puts Loop in
        `automaticBolus` mode; None or 0.0 means temp basal only.

        Upstream's canonical settings list this key twice (0.4, then 0.0), and
        the later entry wins, so automatic bolus is off by default. It is set
        explicitly here instead of relying on that dict.
    include_positive_velocity_and_rc: bool or None
        None leaves upstream's choice in place: False under automatic bolus,
        True under temp basal. Set True to reproduce runs made before upstream
        began sending False under automatic bolus.
    """
    t0, controller_config = get_canonical_controller_config(t0)
    settings = controller_config.controller_settings

    settings['model'] = insulin_type
    settings['partial_application_factor'] = partial_application_factor
    if include_positive_velocity_and_rc is not None:
        settings['includePositiveVelocityAndRC'] = include_positive_velocity_and_rc
    if extra_settings:
        settings.update(extra_settings)

    return t0, controller_config


def _require_keys(data, keys):
    missing = [key for key in keys if key not in data]
    if missing:
        raise KeyError(
            "SwiftLoopController.prepare_inputs no longer provides {}. Upstream's "
            "input format has changed; update loop_config.py rather than letting "
            "these simulations run with different Loop inputs.".format(sorted(missing))
        )


class PresetSwiftLoopController(SwiftLoopController):
    """`SwiftLoopController` with the preset projects' Loop configuration."""

    def __init__(
        self,
        time,
        controller_config,
        emulation=None,
        populate_pump_history=True,
        **kwargs
    ):
        """
        Parameters
        ----------
        emulation: str or None
            Passed to LoopAlgorithm as `emulation`; `loop-1.0` also forces temp
            basal only, because Tidepool Loop 1.0 did not deliver automatic
            boluses. Upstream has no such setting.
        populate_pump_history: bool
            True keeps upstream's behaviour of filling the pump's pre-Loop basal
            history before the first recommendation, so insulin on board is not
            empty at t=0. False reproduces runs made before that fix.
        """
        super().__init__(time, controller_config, **kwargs)
        self.emulation = emulation
        if not populate_pump_history:
            self.pump_history_initialized = True

    def prepare_inputs(self, virtual_patient):
        data = super().prepare_inputs(virtual_patient)
        _require_keys(
            data, ('recommendationType', 'recommendationInsulinType', 'target', 'doses')
        )

        if self.emulation:
            data['emulation'] = self.emulation
            if self.emulation == 'loop-1.0':
                data['recommendationType'] = 'tempBasal'

        # Dose sizing and the insulin-on-board forecast then use the same curve.
        insulin_type = data['recommendationInsulinType']
        for dose in data['doses']:
            dose['insulinType'] = insulin_type

        target_override = getattr(
            virtual_patient.pump.pump_config, 'target_override', None
        )
        if target_override:
            override_start, override_end, lower, upper = target_override
            t_now = self.time
            if override_start <= t_now < override_end:
                # LoopAlgorithm picks each forecast point's target from the latest
                # segment starting at or before it, and ignores endDate. One
                # segment from now therefore applies the override to the whole
                # forecast, rather than only to the part before the override ends.
                data['target'] = [{
                    'startDate': t_now.strftime(DATE_FORMAT),
                    'endDate': (t_now + FORECAST_HORIZON).strftime(DATE_FORMAT),
                    'lowerBound': lower,
                    'upperBound': upper,
                }]

        return data


def build_heart_rate_trace(pa_timeline, t0, sim_length_hours, heart_rate_trace=None):
    """Heart-rate trace covering the activity window only.

    Upstream's `get_heartrate_trace` builds a 5-minute grid and runs one step
    past the end of the activity. This covers exactly the activity's duration,
    on a finer grid. Upstream's `HeartRateTrace` reads the latest value at or
    before the requested time, so on the 5-minute simulation grid this gives the
    activity's heart rate during the activity and 0 outside it.

    Parameters
    ----------
    heart_rate_trace: list or None
        Heart rate per `HR_TRACE_INTERVAL_SECONDS` step, consumed from the start
        of each activity. None means 0 throughout.
    """
    num_steps = int(sim_length_hours * 3600 // HR_TRACE_INTERVAL_SECONDS)
    hr_times = [
        t0 + timedelta(seconds=HR_TRACE_INTERVAL_SECONDS * i) for i in range(num_steps)
    ]
    hr_values = [0] * num_steps

    for event_time in pa_timeline.events:
        activity = pa_timeline.events[event_time]
        start_index = int(
            (event_time - t0).total_seconds() // HR_TRACE_INTERVAL_SECONDS
        )
        end_index = start_index + (activity.duration * 60 // HR_TRACE_INTERVAL_SECONDS)
        trace_index = 0
        for i in range(start_index, end_index):
            if 0 <= i < num_steps and heart_rate_trace:
                hr_values[i] = heart_rate_trace[trace_index]
                trace_index += 1

    return HeartRateTrace(datetimes=hr_times, values=hr_values)


class NoScheduledBasalRecordingPump(ContinuousInsulinPump):
    """A pump that does not record its scheduled basal delivery as a dose.

    Upstream fixed an empty insulin-on-board at t=0 in two places: the pump
    records each interval's scheduled basal on its own timeline, and the
    controller backfills the intervals from before Loop started. This class
    disables the first; `PresetSwiftLoopController(populate_pump_history=False)`
    disables the second.

    Both are on by default. Use this only to reproduce results produced before
    that fix, so that a comparison isolates other changes.
    """

    def _record_scheduled_basal_delivery(self, time):
        return
