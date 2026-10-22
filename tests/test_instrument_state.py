"""仪器状态复用、增量配置、会话更换及故障后重建。"""

import unittest
from threading import Event, Thread
from unittest.mock import Mock

from autotesting.application.instrument_state import InstrumentStateManager
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.method_templates import module_template
from autotesting.domain.models import TestItem
from drivers.scpi_instrument import SpectrumMarker
from tests.test_workflow_test_step import action, flow


class InstrumentStateTest(unittest.TestCase):
    def setUp(self):
        self.provider = Mock()
        self.state = InstrumentStateManager(self.provider)
        self.source = self.provider.signal_source.return_value
        self.analyzer = self.provider.spectrum_analyzer.return_value

    def test_cache_changes_only_after_success_and_is_per_channel(self):
        supply = self.state.power_supply()
        supply.set_voltage(1, 12)
        supply.set_voltage(2, 12)
        supply.set_voltage(1, 12)
        self.assertEqual(2, self.provider.power_supply.return_value.set_voltage.call_count)
        self.source.set_power_dbm.side_effect = [RuntimeError("timeout"), None]
        source = self.state.signal_source()
        with self.assertRaises(RuntimeError):
            source.set_power_dbm(-40)
        source.set_power_dbm(-40)
        self.assertEqual(2, self.source.preset.call_count)

    def test_raw_commands_invalidate_without_inserting_resets_between_commands(self):
        analyzer = self.state.spectrum_analyzer()
        analyzer.set_span_hz(1000)
        analyzer.write("CONF:LPL")
        analyzer.query("READ?")
        self.assertEqual(1, self.analyzer.preset.call_count)
        analyzer.set_span_hz(1000)
        self.assertEqual(2, self.analyzer.preset.call_count)
        self.assertEqual(2, self.analyzer.set_span_hz.call_count)

    def test_reconnect_and_force_policy_rebuild_state(self):
        source = self.state.signal_source()
        source.set_frequency_hz(1e9)
        self.state.begin_item()
        self.state.signal_source().set_frequency_hz(1e9)
        self.assertEqual(1, self.source.preset.call_count)
        self.state.begin_item("always")
        self.state.signal_source().set_frequency_hz(1e9)
        self.assertEqual(2, self.source.preset.call_count)
        replacement = Mock()
        self.provider.signal_source.return_value = replacement
        self.state.signal_source().set_frequency_hz(1e9)
        replacement.preset.assert_called_once()

    def test_mode_change_reapplies_configuration_and_delta_marker_is_cleared(self):
        analyzer = self.state.spectrum_analyzer()
        analyzer.select_spectrum_analyzer()
        analyzer.set_span_hz(1000)
        analyzer.select_phase_noise()
        analyzer.select_spectrum_analyzer()
        analyzer.set_span_hz(1000)
        self.assertEqual(1, self.analyzer.preset.call_count)
        self.assertEqual(2, self.analyzer.set_span_hz.call_count)
        analyzer.peak_marker()
        analyzer.delta_marker_at_offset(1000)
        analyzer.peak_marker()
        self.assertEqual(2, self.analyzer.reset_marker_mode.call_count)

    def test_closing_unknown_output_does_not_reset_or_mark_configuration_known(self):
        source = self.state.signal_source()
        source.set_output(False)
        self.source.preset.assert_not_called()
        source.set_frequency_hz(1e9)
        self.source.preset.assert_called_once()

    def test_force_policy_does_not_invalidate_instruments_unused_by_computation(self):
        source = self.state.signal_source()
        source.set_frequency_hz(1e9)
        self.state.begin_item("always")
        self.state.begin_item("auto")
        self.state.signal_source().set_frequency_hz(1e9)
        self.source.preset.assert_called_once()
        self.source.set_frequency_hz.assert_called_once()

    def test_slow_rf_query_does_not_block_background_power_sampling(self):
        entered, release, sampled = Event(), Event(), Event()
        self.analyzer.peak_marker.side_effect = lambda: (entered.set(), release.wait(2))
        self.provider.power_supply.return_value.measure_power.side_effect = lambda _: sampled.set()
        analyzer = self.state.spectrum_analyzer()
        reader = Thread(target=analyzer.peak_marker)
        sampler = Thread(target=lambda: self.state.power_supply().measure_power(1))
        try:
            reader.start()
            self.assertTrue(entered.wait(1))
            sampler.start()
            self.assertTrue(sampled.wait(.5), "射频仪器 I/O 不应阻塞独立电源的采样")
        finally:
            release.set()
            reader.join(2)
            if sampler.ident is not None:
                sampler.join(2)

    def test_measure_calculate_statistics_then_measure_reuses_both_rf_instruments(self):
        def method(key, power=-40):
            return TestItem(key, {"steps": "testWorkflowSteps", "Workflow": module_template("testGainSteps"),
                                  "WorkflowInputs": {"SSPow": power}})
        first, second = method("A"), method("B", -35)
        calculation = TestItem("C", {"steps": "testWorkflowSteps", "Workflow": flow([
            action("dependency_value", reference="A", target="gain"), action("output", expression="gain")])})
        config = Mock()
        config.list_test_items.return_value = [first, calculation, second]
        waits = []
        self.analyzer.peak_marker.return_value = SpectrumMarker(29e9, -5)
        runner = TestExecutionService(config, self.provider, sleep=waits.append)
        for item in (first, calculation, second):
            runner.execute_test_item(item)
        self.assertEqual(1, self.source.preset.call_count)
        self.assertEqual(1, self.analyzer.preset.call_count)
        self.assertEqual(1, waits.count(.8))
        self.assertEqual(1, self.analyzer.set_center_frequency_hz.call_count)
        self.assertEqual(1, self.source.configure_cw.call_count)
        self.source.set_power_dbm.assert_called_once_with(-35)
        self.assertTrue(any(event["reused"] for event in runner.result("B").metadata["instrument_actions"]))
        # 最终 RF 仍按原测试方法关闭。
        self.assertEqual(False, self.source.set_output.call_args.args[0])

    def test_failed_measurement_invalidates_used_instruments_for_next_item(self):
        config = Mock()
        first = TestItem("A", {"steps": "testWorkflowSteps", "Workflow": module_template("testGainSteps")})
        config.list_test_items.return_value = [first]
        runner = TestExecutionService(config, self.provider, sleep=lambda _: None)
        self.analyzer.peak_marker.side_effect = [RuntimeError("query failed"), SpectrumMarker(29e9, -5)]
        with self.assertRaises(RuntimeError):
            runner.execute_test_item(first)
        runner.execute_test_item(first)
        self.assertEqual(2, self.source.preset.call_count)
        self.assertEqual(2, self.analyzer.preset.call_count)
