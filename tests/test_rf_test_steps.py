"""YAML 射频测试步骤测试；使用模拟仪器，不访问真实硬件。"""

import unittest

from autotesting.application.rf_test_steps import (
    GainFlatnessTestStep,
    GainTestStep,
    Imd3TestStep,
    PhaseNoiseTestStep,
    SaturationPowerTestStep,
    StepParameters,
    TestExecutionContext,
    TestStepConfigurationError,
    create_default_test_step_registry,
    numeric_result,
    test_step,
)
from autotesting.domain.models import TestItem
from autotesting.domain.test_results import MeasurementPoint, TestResult, TestStatus
from drivers.scpi_instrument import SpectrumMarker


class FakeSignalSource:
    def __init__(self) -> None:
        self.calls = []

    def configure_cw(self, frequency_hz, power_dbm) -> None:
        self.calls.append(("configure", frequency_hz, power_dbm))

    def preset(self) -> None:
        self.calls.append(("preset",))

    def set_frequency_hz(self, frequency_hz) -> None:
        self.calls.append(("frequency", frequency_hz))

    def set_power_dbm(self, power_dbm) -> None:
        self.calls.append(("power", power_dbm))

    def set_output(self, enabled) -> None:
        self.calls.append(("output", enabled))

    def set_modulation_output(self, enabled) -> None:
        self.calls.append(("modulation", enabled))

    def configure_multitone_arb(self, spacing_hz, tone_count=2) -> None:
        self.calls.append(("multitone", spacing_hz, tone_count))


class FakeSpectrumAnalyzer:
    def __init__(self, peaks=None, phase_noise=None, delta=-30.0) -> None:
        self.calls = []
        self.peaks = list(peaks or [])
        self.phase_noise = dict(phase_noise or {})
        self.delta = delta

    def preset(self) -> None:
        self.calls.append(("preset",))

    def select_spectrum_analyzer(self) -> None:
        self.calls.append(("select",))

    def select_phase_noise(self) -> None:
        self.calls.append(("select_phase_noise",))

    def configure_phase_noise_log_plot(self) -> None:
        self.calls.append(("configure_log_plot",))

    def set_phase_noise_carrier_frequency_hz(self, frequency_hz) -> None:
        self.calls.append(("carrier_frequency", frequency_hz))

    def set_phase_noise_decade_table(self, enabled) -> None:
        self.calls.append(("decade_table", enabled))

    def set_phase_noise_averaging(self, enabled) -> None:
        self.calls.append(("phase_noise_average", enabled))

    def search_phase_noise_carrier(self, timeout_seconds=18.0, *, check_cancelled=None) -> None:
        if check_cancelled is not None:
            check_cancelled()
        self.carrier_search_timeout = timeout_seconds
        self.calls.append(("carrier_search",))

    def phase_noise_marker_at(self, offset_hz, marker=1):
        self.calls.append(("phase_noise_marker", offset_hz, marker))
        return self.phase_noise[offset_hz]

    def position_phase_noise_marker(self, offset_hz, marker=1):
        self.calls.append(("phase_noise_position", offset_hz, marker))
        self._phase_noise_offset = offset_hz

    def read_phase_noise_marker(self, marker=1):
        self.calls.append(("phase_noise_read", marker))
        return self.phase_noise[self._phase_noise_offset]

    def set_center_frequency_hz(self, value) -> None:
        self.calls.append(("center", value))

    def set_span_hz(self, value) -> None:
        self.calls.append(("span", value))

    def set_reference_level_dbm(self, value) -> None:
        self.calls.append(("reference", value))

    def set_amplitude_offset_db(self, value) -> None:
        self.calls.append(("offset", value))

    def set_resolution_bandwidth_hz(self, value, auto=False) -> None:
        self.calls.append(("rbw", value, auto))

    def set_video_bandwidth_hz(self, value, auto=False) -> None:
        self.calls.append(("vbw", value, auto))

    def set_continuous_sweep(self, enabled) -> None:
        self.calls.append(("continuous", enabled))

    def peak_marker(self, marker=1):
        self.calls.append(("peak", marker))
        return self.peaks.pop(0)

    def delta_marker_at_offset(self, offset_hz, marker=1):
        self.calls.append(("delta", offset_hz, marker))
        return self.delta

    def reset_marker_mode(self, marker=1):
        self.calls.append(("marker_mode_off", marker))


class FakeInstrumentProvider:
    def __init__(self, source=None, analyzer=None) -> None:
        self.source = source or FakeSignalSource()
        self.analyzer = analyzer or FakeSpectrumAnalyzer()

    def signal_source(self):
        return self.source

    def spectrum_analyzer(self):
        return self.analyzer


def item(item_id, step, **parameters):
    return TestItem(item_id, {"name": item_id, "steps": step, **parameters})



def execute_phase_noise(selected, context):
    """用新相噪点表验证既有射频测量样本。"""
    from autotesting.application.method_templates import module_template
    from autotesting.application.workflow_test_step import WorkflowTestStep
    from autotesting.application.rf_test_steps import _phase_noise_bounds, StepParameters
    mode, targets = _phase_noise_bounds(StepParameters(selected),len(selected.parameters['PNOffsetsHz']))
    workflow=module_template('testPNSteps')
    names={spec['name'] for spec in workflow['inputs']}
    values={key:value for key,value in selected.parameters.items() if key in names}
    values['PNPoints']=[{'offset_hz':offset,'mode':mode,'minimum':lower if lower is not None else -120,
        'maximum':upper if upper is not None else 0} for offset,(lower,upper) in zip(selected.parameters['PNOffsetsHz'],targets)]
    return WorkflowTestStep().execute(TestItem(selected.item_id,{'steps':'testWorkflowSteps','Workflow':workflow,'WorkflowInputs':values}),context)

class RfTestStepsTest(unittest.TestCase):
    def test_four_limit_directions_apply_to_numeric_results(self) -> None:
        target = item("custom", "custom")
        self.assertEqual(TestStatus.PASSED, numeric_result(target, 10, minimum=10).status)
        self.assertEqual(TestStatus.PASSED, numeric_result(target, 20, maximum=20).status)
        self.assertEqual(TestStatus.PASSED, numeric_result(target, 15, minimum=10, maximum=20, mode="inside").status)
        self.assertEqual(TestStatus.FAILED, numeric_result(target, 10, minimum=10, maximum=20, mode="outside").status)
        self.assertEqual(TestStatus.PASSED, numeric_result(target, 9, minimum=10, maximum=20, mode="outside").status)
        self.assertEqual(TestStatus.PASSED, numeric_result(target, 21, minimum=10, maximum=20, mode="outside").status)

    def test_phase_noise_interval_and_outside_limits(self) -> None:
        parameters = dict(SSFreq=1400, SSPow=-40, PNOffsetsHz=[1000],
                          idealValue=[-80, -70], LimitMode="inside")
        context = lambda: TestExecutionContext(
            FakeInstrumentProvider(analyzer=FakeSpectrumAnalyzer(phase_noise={1000: -75})),
            sleep=lambda _seconds: None,
        )
        self.assertEqual(TestStatus.PASSED, execute_phase_noise(
            item("PN", "testPNSteps", **parameters), context()).status)
        parameters["LimitMode"] = "outside"
        self.assertEqual(TestStatus.FAILED, execute_phase_noise(
            item("PN", "testPNSteps", **parameters), context()).status)
        parameters["idealValue"] = [-80]
        with self.assertRaisesRegex(TestStepConfigurationError, "idealValue"):
            PhaseNoiseTestStep().validate(item("PN", "testPNSteps", **parameters))

    def test_phase_noise_accepts_one_target_pair_per_offset(self) -> None:
        test_item = item("PN", "testPNSteps", SSFreq=1400, SSPow=-40,
                         PNOffsetsHz=[1000, 10000], idealValue=[[-80, -70], [-90, -80]],
                         LimitMode="inside")
        analyzer = FakeSpectrumAnalyzer(phase_noise={1000: -75, 10000: -85})
        result = execute_phase_noise(test_item, TestExecutionContext(
            FakeInstrumentProvider(analyzer=analyzer), sleep=lambda _s: None))
        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual([{"minimum": -80.0, "maximum": -70.0},
                          {"minimum": -90.0, "maximum": -80.0}], result.expected)

    def test_registry_exposes_all_yaml_step_names(self) -> None:
        self.assertEqual(
            (
                "testGainSteps",
                "testDeltSteps",
                "testPNSteps",
                "testPowerSteps",
                "testIMDSteps",
            ),
            create_default_test_step_registry().names[:5],
        )

    def test_gain_uses_path_loss_and_turns_output_off(self) -> None:
        source = FakeSignalSource()
        analyzer = FakeSpectrumAnalyzer(peaks=[SpectrumMarker(29e9, 25.0)])
        test_item = item(
            "Gain1",
            "testGainSteps",
            SSFreq=1400,
            SSPow=-40,
            idealValue=65,
            SAMidFreq=29000,
            SASpan=5,
            SARLEV=35,
            SSPathLoss=2,
        )

        waits = []
        result = GainTestStep().execute(
            test_item,
            TestExecutionContext(FakeInstrumentProvider(source, analyzer),
                                 measurement_delay_seconds=1.25, sleep=waits.append),
        )

        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(67.0, result.value)
        self.assertEqual(("output", False), source.calls[-1])
        self.assertIn(("center", 29e9), analyzer.calls)
        self.assertIn(("continuous", True), analyzer.calls)
        self.assertEqual([0.8, 1.85], waits)

    def test_gain_interval_direction_changes_runtime_verdict(self) -> None:
        parameters = dict(SSFreq=1400, SSPow=-40, SAMidFreq=29000,
                          SASpan=5, SARLEV=35, idealValue=[60, 70])
        def measure(mode):
            analyzer = FakeSpectrumAnalyzer(peaks=[SpectrumMarker(29e9, 25.0)])
            return GainTestStep().execute(
                item("Gain", "testGainSteps", LimitMode=mode, **parameters),
                TestExecutionContext(FakeInstrumentProvider(analyzer=analyzer), sleep=lambda _s: None),
            )
        self.assertEqual(TestStatus.PASSED, measure("inside").status)
        self.assertEqual(TestStatus.FAILED, measure("outside").status)
        parameters["idealValue"] = [60]
        with self.assertRaisesRegex(TestStepConfigurationError, "idealValue"):
            GainTestStep().validate(item("Gain", "testGainSteps", LimitMode="outside", **parameters))

    def test_gain_applies_runtime_attenuation_to_analyzer(self) -> None:
        analyzer = FakeSpectrumAnalyzer(peaks=[SpectrumMarker(29e9, 25.0)])
        test_item = item(
            "Gain1",
            "testGainSteps",
            SSFreq=1400,
            SSPow=-40,
            idealValue=65,
            SAMidFreq=29000,
            SASpan=5,
            SARLEV=35,
        )

        GainTestStep().execute(
            test_item,
            TestExecutionContext(
                FakeInstrumentProvider(analyzer=analyzer),
                analyzer_amplitude_offset_db=20,
                sleep=lambda _s: None,
            ),
        )

        self.assertIn(("offset", 20), analyzer.calls)

    def test_gain_points_collect_hidden_delphi_style_points_for_flatness(self) -> None:
        source = FakeSignalSource()
        analyzer = FakeSpectrumAnalyzer(
            peaks=[SpectrumMarker(29e9, 25.0), SpectrumMarker(29.05e9, 24.0)]
        )
        test_item = item(
            "Gain1",
            "testGainSteps",
            SSPow=-40,
            idealValue=63,
            LimitMode="minimum",
            SASpan=5,
            SARLEV=35,
            GainPoints=[
                {"name": "29.00GHz", "SSFreq": 1400, "SAMidFreq": 29000},
                {"name": "29.05GHz", "SSFreq": 1450, "SAMidFreq": 29050},
            ],
        )

        result = GainTestStep().execute(
            test_item,
            TestExecutionContext(FakeInstrumentProvider(source, analyzer), sleep=lambda _s: None),
        )

        self.assertEqual(65.0, result.value)
        self.assertEqual([65.0, 64.0], [point.value for point in result.measurements])
        self.assertIn(("frequency", 1_450_000_000.0), source.calls)

    def test_flatness_resolves_display_names_and_is_measured_without_limit(self) -> None:
        prior_results = {
            "Gain1": TestResult("Gain1", "GV1.4GHz", "testGainSteps", TestStatus.PASSED, 65.0, "dB"),
            "Gain2": TestResult("Gain2", "GV1.9GHz", "testGainSteps", TestStatus.PASSED, 64.2, "dB"),
            "Gain3": TestResult("Gain3", "GV2.4GHz", "testGainSteps", TestStatus.PASSED, 65.4, "dB"),
        }
        test_item = item(
            "Delt",
            "testDeltSteps",
            CalcItem=["GV1.4GHz", "GV1.9GHz", "GV2.4GHz"],
        )

        result = GainFlatnessTestStep().execute(
            test_item,
            TestExecutionContext(FakeInstrumentProvider(), results_by_id=prior_results),
        )

        self.assertAlmostEqual(1.2, result.value)
        self.assertEqual(TestStatus.MEASURED, result.status)

    def test_flatness_accepts_one_gain_result_containing_multiple_points(self) -> None:
        gain_result = TestResult(
            "Gain1",
            "Gain sweep",
            "testGainSteps",
            TestStatus.PASSED,
            65.0,
            "dB",
            measurements=(
                MeasurementPoint("point 1", 65.0, "dB"),
                MeasurementPoint("point 2", 63.5, "dB"),
            ),
        )
        test_item = item("Delt", "testDeltSteps", CalcItem=["Gain1"], idealValue=5)

        result = GainFlatnessTestStep().execute(
            test_item,
            TestExecutionContext(FakeInstrumentProvider(), results_by_id={"Gain1": gain_result}),
        )

        self.assertEqual(1.5, result.value)
        self.assertEqual(TestStatus.PASSED, result.status)

    def test_phase_noise_measures_each_configured_offset(self) -> None:
        analyzer = FakeSpectrumAnalyzer(
            phase_noise={1000: -73.0, 10000: -83.0},
        )
        test_item = item(
            "PN",
            "testPNSteps",
            SSFreq=1400,
            SSPow=-40,
            idealValue=[-63, -73],
            SAFreq=29000,
            SASpan=5,
            SARLEV=35,
            PNOffsetsHz=[1000, 10000],
            PNMeasureSpanHz=[1000, 10000],
            PNRBWHz=[100, 1000],
            PNVBWHz=[100, 1000],
        )

        waits = []
        result = execute_phase_noise(
            test_item,
            TestExecutionContext(FakeInstrumentProvider(analyzer=analyzer),
                                 measurement_delay_seconds=1.25, sleep=waits.append),
        )

        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual([-73.0, -83.0], [point.value for point in result.measurements])
        self.assertIn(("select_phase_noise",), analyzer.calls)
        self.assertIn(("configure_log_plot",), analyzer.calls)
        self.assertIn(("carrier_search",), analyzer.calls)
        self.assertIn(("phase_noise_position", 1000.0, 1), analyzer.calls)
        self.assertIn(("phase_noise_read", 1), analyzer.calls)
        self.assertEqual(("select",), analyzer.calls[-1])
        self.assertEqual(18.0, analyzer.carrier_search_timeout)
        self.assertEqual([0.1, 0.1, 0.2, 1.3, 1.3], waits)

    def test_phase_noise_rejects_offset_and_limit_count_mismatch(self) -> None:
        test_item = item(
            "PN",
            "testPNSteps",
            SSFreq=1400,
            SSPow=-40,
            idealValue=[-63],
            SAFreq=29000,
            SASpan=5,
            SARLEV=35,
            PNOffsetsHz=[1000, 10000],
            PNMeasureSpanHz=1000,
            PNRBWHz=100,
        )
        with self.assertRaisesRegex(TestStepConfigurationError, "数量必须与 idealValue 一致"):
            execute_phase_noise(test_item, TestExecutionContext(FakeInstrumentProvider()))

    def test_phase_noise_measures_all_configured_offsets_without_count_limit(self) -> None:
        offsets = [100.0 * (index + 1) for index in range(12)]
        analyzer = FakeSpectrumAnalyzer(phase_noise={offset: -70.0 for offset in offsets})
        test_item = item(
            "PN", "testPNSteps", SSFreq=1400, SSPow=-40,
            PNOffsetsHz=offsets, idealValue=[[-80, -60] for _ in offsets],
            LimitMode="inside",
        )

        result = execute_phase_noise(
            test_item,
            TestExecutionContext(FakeInstrumentProvider(analyzer=analyzer), sleep=lambda _s: None),
        )

        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(offsets, [point.metadata["offset_hz"] for point in result.measurements])
        self.assertEqual(12, len([call for call in analyzer.calls if call[0] == "phase_noise_position"]))

    def test_phase_noise_rejects_duplicate_offsets(self) -> None:
        test_item = item("PN", "testPNSteps", SSFreq=1400, SSPow=-40,
                         PNOffsetsHz=[1000, 1000], idealValue=[-60, -60])
        with self.assertRaisesRegex(TestStepConfigurationError, "不能重复"):
            PhaseNoiseTestStep().validate(test_item)

    def test_power_step_stops_when_output_increment_reaches_saturation_threshold(self) -> None:
        analyzer = FakeSpectrumAnalyzer(
            peaks=[
                SpectrumMarker(29e9, 25.0),
                SpectrumMarker(29e9, 26.0),
                SpectrumMarker(29e9, 27.0),
                SpectrumMarker(29e9, 27.2),
            ]
        )
        test_item = item(
            "power1",
            "testPowerSteps",
            SSFreq=1400,
            SSStartPow=-40,
            SSStopPow=-35,
            SSPowStep=1,
            SaturationDeltaDb=0.25,
            SAMidFreq=29000,
            SASpan=5,
            SARLEV=35,
            idealValue=27,
        )

        waits = []
        result = SaturationPowerTestStep().execute(
            test_item,
            TestExecutionContext(FakeInstrumentProvider(analyzer=analyzer),
                                 measurement_delay_seconds=1.25, sleep=waits.append),
        )

        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(27.2, result.value)
        self.assertTrue(result.metadata["saturation_detected"])
        self.assertEqual(0.2, result.metadata["saturation_delta_db"])
        self.assertEqual(4, len(result.measurements))
        self.assertEqual([0.8, 1.35, 1.35, 1.35, 1.35], waits)

    def test_imd3_uses_single_source_internal_multitone(self) -> None:
        source = FakeSignalSource()
        analyzer = FakeSpectrumAnalyzer(
            peaks=[
                SpectrumMarker(29_000_500_000, 35.0),
                SpectrumMarker(29_000_500_000, 36.0),
            ],
            delta=-27.0,
        )
        test_item = item(
            "imd3_1",
            "testIMDSteps",
            SSFreq=1400,
            SSStartPow=-40,
            ToneSpacingHz=1e6,
            SAMidFreq=29000,
            SASpan=5,
            SARLEV=35,
            idealValue=-24,
        )

        waits = []
        result = Imd3TestStep().execute(
            test_item,
            TestExecutionContext(
                FakeInstrumentProvider(source, analyzer),
                measurement_delay_seconds=1.25,
                sleep=waits.append,
            ),
        )

        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(-27, result.value)
        self.assertIn(("configure", 1_400_000_000.0, -40.0), source.calls)
        self.assertIn(("multitone", 1_000_000.0, 2), source.calls)
        self.assertIn(("marker_mode_off", 1), analyzer.calls)
        self.assertIn(("delta", 1_000_000.0, 1), analyzer.calls)
        self.assertEqual(("output", False), source.calls[-1])
        self.assertEqual([2.0, 1.35, 1.35], waits)

    def test_decorated_function_is_resolved_by_its_function_name(self) -> None:
        @test_step(required_parameters=("idealValue",))
        def testSimpleCustom(item, context):
            parameters = StepParameters(item)
            return numeric_result(item, 12.5, "dB", minimum=parameters.number("idealValue"))

        registry = create_default_test_step_registry()
        test_item = item("custom", "testSimpleCustom", idealValue=12)
        result = registry.resolve("testSimpleCustom").execute(
            test_item, TestExecutionContext(FakeInstrumentProvider())
        )

        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(12.5, result.value)

    def test_decorated_function_can_return_simple_value_and_unit(self) -> None:
        @test_step("testSimpleValue", required_parameters=("idealValue",))
        def simple_value(item, context):
            return 18.25, "dBm"

        test_item = item(
            "custom_value",
            "testSimpleValue",
            idealValue=18,
            LimitMode="minimum",
        )
        result = create_default_test_step_registry().resolve("testSimpleValue").execute(
            test_item, TestExecutionContext(FakeInstrumentProvider())
        )

        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(18.25, result.value)
        self.assertEqual("dBm", result.unit)


if __name__ == "__main__":
    unittest.main()
