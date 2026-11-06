"""模块算法等价性、方法版本、依赖采样、多列结果及调用表单。"""

import os
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from autotesting.application.method_templates import builtin_methods, module_template, validate_method_reference
from autotesting.application.workflow_inputs import resolve_inputs
from autotesting.application.workflow_modules import module_item, module_step, workflow_columns, workflow_dependencies
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow
from autotesting.application.rf_test_steps import TestExecutionCancelled, TestExecutionContext, TestExecutionError
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.power_sampling import PowerSampler
from autotesting.domain.models import ConfigurationError, ProjectConfig, ProjectInfo, TestItem
from autotesting.domain.test_results import MeasurementPoint, TestResult, TestStatus
from autotesting.infrastructure.yaml_method_repository import TestMethodLibrary
from autotesting.presentation.windows.config_editor_window import ConfigEditorDialog
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from autotesting.presentation.windows.workflow_inputs_widget import WorkflowInputsWidget, ChannelsInput
from autotesting.presentation.windows.main_window import MainWindow
from autotesting.application.config_service import ConfigService
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
from autotesting.infrastructure.sqlite_test_data_repository import SqliteTestDataRepository
from drivers.scpi_instrument import SpectrumMarker
from tests.test_workflow_test_step import action, flow, item
from tests.qt_helpers import wait_until


def provider():
    instruments = Mock()
    instruments.spectrum_analyzer.return_value.peak_marker.return_value = SpectrumMarker(29e9, -5)
    instruments.spectrum_analyzer.return_value.read_phase_noise_marker.side_effect = [-65., -75., -85., -95.]
    instruments.spectrum_analyzer.return_value.delta_marker_at_offset.return_value = -40.
    instruments.power_supply.return_value.measure_power.side_effect = lambda channel: float(channel)
    return instruments


def previous_results():
    return {key: TestResult(key, key, "testGainSteps", TestStatus.PASSED, value, "dB",
        measurements=(MeasurementPoint(key, value, "dB"),),
        metadata={"power_samples": [{"elapsed_seconds": 0, "channels": {"1": power}}]})
        for key, value, power in (("Gain1", 30., 2.), ("Gain2", 32., 4.))}


class WorkflowMethodTest(unittest.TestCase):
    def test_all_six_templates_preserve_algorithm_values_points_limits_and_status(self):
        # 固定样本来自迁移前的六个算法，避免与兼容入口自我比较。
        original = json.loads((Path(__file__).parent / "fixtures/method_results.json").read_text(encoding="utf-8"))
        for entry in builtin_methods():
            if entry["id"].removeprefix("builtin.") not in original:
                continue
            with self.subTest(method=entry["name"]):
                workflow = entry["workflow"]
                direct = original[entry["id"].removeprefix("builtin.")]
                actual = WorkflowTestStep().execute(item(workflow, name="measurement"), TestExecutionContext(provider(),
                    results_by_id=previous_results(), sleep=lambda _: None))
                if entry["id"] == "builtin.testIMDSteps":
                    # 首发使用自定义 IMD3：单边上限判定，取代旧版双边阈值。
                    direct = deepcopy(direct)
                    direct["status"] = "passed"
                    direct["expected"] = -35.0
                    direct["measurements"][-1]["passed"] = True
                    direct["measurements"][-1]["limit"] = -35.0
                    direct["measurements"][-1]["metadata"]["minimum"] = None
                    direct["metadata"]["target_output_dbm"] = 20
                self.assertEqual((direct["value"], direct["status"], direct["expected"], direct["unit"]),
                                 (actual.value, actual.status, actual.expected, actual.unit))
                from dataclasses import asdict
                actual_points=[asdict(point) for point in actual.measurements]
                self.assertEqual(len(direct["measurements"]),len(actual_points))
                for expected,point in zip(direct["measurements"],actual_points):
                    point["metadata"]={key:point["metadata"][key] for key in expected["metadata"]}
                    self.assertEqual(expected,point)
                self.assertEqual(direct["metadata"], {key: actual.metadata[key] for key in direct["metadata"]})
                self.assertEqual("Custom", actual.item_id)

    def test_versioned_methods_are_immutable_and_snapshots_run_without_library(self):
        with tempfile.TemporaryDirectory() as directory:
            library = TestMethodLibrary(Path(directory) / "methods.yaml")
            workflow = flow([action("output", expression="7")])
            first = library.publish(workflow)
            workflow["steps"][0]["expression"] = "8"
            second = library.publish(workflow, first["id"])
            reloaded = TestMethodLibrary(library.path).entries()
            self.assertEqual([1, 2], [entry["version"] for entry in reloaded if entry["id"] == first["id"]])
            self.assertEqual("7", first["workflow"]["steps"][0]["expression"])
            selected = item(first["workflow"], WorkflowMethod=library.reference(first))
            self.assertEqual(7, WorkflowTestStep().execute(selected, TestExecutionContext(None)).value)
            selected.parameters["Workflow"]["steps"][0]["expression"] = "9"
            with self.assertRaisesRegex(ConfigurationError, "版本"):
                validate_method_reference(selected.parameters)

    def test_invalid_library_publish_does_not_change_file(self):
        with tempfile.TemporaryDirectory() as directory:
            library = TestMethodLibrary(Path(directory) / "methods.yaml")
            library.publish(flow([action("output")]))
            original = library.path.read_bytes()
            with self.assertRaises(ConfigurationError):
                library.publish(flow([action("output", expression="missing")]))
            self.assertEqual(original, library.path.read_bytes())

    def test_external_dependencies_are_prevalidated_sampled_and_invalidated_on_retest(self):
        gain = TestItem("Gain1", {"steps": "testWorkflowSteps", "Workflow": module_template("testGainSteps")})
        power = TestItem("Power", {"steps": "testWorkflowSteps", "Workflow": module_template("testPowerConsumptionSteps"),
                                  "WorkflowInputs": {"CalcItem": ["Gain1"], "PowerChannels": [1, 2]}})
        config = Mock()
        config.list_test_items.return_value = [gain, power]
        runner = TestExecutionService(config, provider(), sleep=lambda _: None)
        self.assertEqual({}, runner.validate_configuration())
        self.assertIn("Power", runner.validate_execution_plan(["Power", "Gain1"]))
        with patch.object(PowerSampler, "INTERVAL_SECONDS", 3600):
            result = runner.execute_items(["Gain1", "Power"])[-1]
        self.assertEqual(3, result.value)
        self.assertEqual([1, 2], result.metadata["channels"])
        self.assertEqual(2, result.metadata["sample_count"])
        runner.execute_test_item(gain)
        self.assertNotIn("Power", runner.results)

    def test_internal_gain_modules_feed_flatness_and_power_without_external_dependencies(self):
        gain = action("module", method="testGainSteps", parameters=resolve_inputs(module_template("testGainSteps")), target="gainA")
        gain_b = deepcopy(gain)
        gain_b["target"] = "gainB"
        flat = action("module", method="testDeltSteps", parameters={"CalcItem": ["gainA", "gainB"]}, target="flatness")
        power = action("module", method="testPowerConsumptionSteps", parameters={"CalcItem": ["gainA", "gainB"],
            "PowerChannels": [1, 2], "PowerStatistic": "average"}, target="power")
        workflow = flow([gain, gain_b, flat, power, action("module_output", source="power")])
        self.assertEqual([], workflow_dependencies(item(workflow)))
        context = TestExecutionContext(provider(), sleep=lambda _: None)
        context.instruments.spectrum_analyzer.return_value.peak_marker.side_effect = [SpectrumMarker(29e9, -5), SpectrumMarker(29e9, -4)]
        with patch.object(PowerSampler, "INTERVAL_SECONDS", 3600):
            result = WorkflowTestStep().execute(item(workflow), context)
        self.assertEqual(3, result.value)
        self.assertEqual(1, result.metadata["workflow_variables"]["flatness"])
        self.assertEqual(4, result.metadata["sample_count"])

    def test_forward_conditional_and_self_module_dependencies_are_rejected(self):
        module = action("module", method="testDeltSteps", parameters={"CalcItem": ["later"]}, target="first")
        later = action("module", method="testDeltSteps", parameters={"CalcItem": ["external"]}, target="later")
        for nodes in ([module, later], [dict(module, target="later")],
                      [action("if", condition="True", then=[later]), module]):
            with self.subTest(nodes=nodes), self.assertRaises(ConfigurationError):
                validate_workflow(flow([*nodes, action("output")]))

    def test_dependency_values_and_named_columns_keep_per_point_judgment(self):
        workflow = flow([action("dependency_values", reference="Gain1", unit="dB", target="gains"),
            action("record", key="minimum", label="最低增益", expression="min(gains)", unit="dB", judge=True, minimum="31", maximum="40"),
            action("record", key="average", label="平均增益", expression="mean(gains)", unit="dB"),
            action("output", expression="mean(gains)", unit="dB")])
        result = WorkflowTestStep().execute(item(workflow), TestExecutionContext(None, results_by_id=previous_results()))
        self.assertEqual(TestStatus.FAILED, result.status)
        self.assertEqual([False, None], [point.passed for point in result.measurements])
        self.assertEqual(["minimum", "average"], [entry[0] for entry in workflow_columns(item(workflow))])

    def test_nested_interval_targets_and_reference_inputs_preserve_native_types(self):
        workflow = module_template("testPNSteps")
        values = {"PNPoints":[{"offset_hz":o,"mode":"inside","minimum":lo,"maximum":hi} for o,(lo,hi) in zip([100,1000,10000,100000],[[-70,-60],[-80,-70],[-90,-80],[-100,-90]])]}
        validate_workflow(workflow, values)
        result = WorkflowTestStep().execute(item(workflow, WorkflowInputs=values), TestExecutionContext(provider(), sleep=lambda _: None))
        self.assertEqual(TestStatus.PASSED, result.status)
        self.assertEqual(4, len(workflow_columns(item(workflow, WorkflowInputs=values))))

    def test_cancelled_module_preserves_partial_points_version_and_keeps_dc_power_on(self):
        entry = next(entry for entry in TestMethodLibrary().entries() if entry["id"] == "builtin.testPNSteps")
        selected = item(entry["workflow"], WorkflowMethod=TestMethodLibrary.reference(entry),
                        PowerOn={"Enabled": True, "Channel": 1, "Voltage": 12},
                        PowerOff={"Enabled": True, "Channel": 1})
        config, instruments = Mock(), provider()
        config.list_test_items.return_value = [selected]
        def wait(_seconds):
            if instruments.spectrum_analyzer.return_value.read_phase_noise_marker.call_count:
                runner.request_cancel()
        runner = TestExecutionService(config, instruments, sleep=wait)
        with self.assertRaises(TestExecutionCancelled):
            runner.execute_test_item(selected)
        result = runner.result(selected.item_id)
        self.assertEqual(1, len(result.measurements))
        self.assertEqual(-65, result.measurements[0].value)
        self.assertEqual(100, result.measurements[0].metadata["offset_hz"])
        self.assertEqual(entry["sha256"], result.metadata["workflow_method"]["sha256"])
        self.assertEqual("cancelled", result.metadata["workflow_trace"][-1]["status"])
        instruments.power_supply.return_value.set_output.assert_called_once_with(1, True)

    def test_module_respects_enclosing_workflow_timeout(self):
        clock = [100.0]
        workflow = module_template("testGainSteps")
        workflow["timeout_seconds"] = 1
        context = TestExecutionContext(provider(), sleep=lambda seconds: clock.__setitem__(0, clock[0] + seconds))
        with patch("autotesting.application.workflow_test_step.time.monotonic", side_effect=lambda: clock[0]):
            with self.assertRaisesRegex(TestExecutionError, "超时"):
                WorkflowTestStep().execute(item(workflow), context)
        context.instruments.spectrum_analyzer.return_value.peak_marker.assert_not_called()

    def test_gain_points_and_bandwidth_options_are_available_through_method_inputs(self):
        workflow = module_template("testGainSteps")
        values = {"GainPoints": [{"name": "低频点", "SSFreq": 1400}, {"name": "高频点", "SSFreq": 1500}],
                  "SARBWAuto": False, "SARBWHz": 10000}
        instruments = provider()
        result = WorkflowTestStep().execute(item(workflow, WorkflowInputs=values), TestExecutionContext(instruments, sleep=lambda _: None))
        self.assertEqual(["低频点", "高频点"], [point.name for point in result.measurements])
        instruments.spectrum_analyzer.return_value.set_resolution_bandwidth_hz.assert_called_with(10000)

    def test_dynamic_module_binding_rejects_wrong_type_before_instrument_access(self):
        workflow = flow([action("power_measure", target="measured"), action("set", target="enabled", expression="True"),
            action("module", method="testGainSteps", target="gain", parameters={"SSFreq": "${enabled}", "SSPow": "${measured}"}),
            action("output")])
        instruments = provider()
        with self.assertRaises(ConfigurationError):
            validate_workflow(workflow)
        instruments.power_supply.assert_not_called()

    def test_module_uses_updated_internal_values_instead_of_invalid_initial_values(self):
        template = module_template("testGainSteps")
        node = action("module", method="testGainSteps", parameters={spec["name"]:"${"+spec["name"]+"}" for spec in template["inputs"]}, target="measurement")
        parameters = module_item(node, resolve_inputs(template)).parameters
        node["parameters"] = {key: value for key, value in parameters.items() if key not in {"steps", "name"}}
        node["parameters"]["SSFreq"] = "${frequency}"
        workflow = flow([action("set", target="frequency", expression="1400"), node,
                         action("module_output", source="measurement")], {"frequency": 0})
        instruments = provider()
        validate_workflow(workflow)
        WorkflowTestStep().execute(item(workflow), TestExecutionContext(instruments, sleep=lambda _: None))
        self.assertEqual(1.4e9, instruments.signal_source.return_value.configure_cw.call_args.args[0])

    def test_portable_example_validates_dependencies_without_accessing_instruments(self):
        config = ConfigService(YamlConfigRepository())
        config.load(Path(__file__).parents[1] / "configs/examples/method_library.example.yaml")
        instruments = Mock()
        runner = TestExecutionService(config, instruments)
        self.assertEqual({}, runner.validate_configuration())
        self.assertEqual([], instruments.mock_calls)

    def test_continue_on_error_preserves_workflow_diagnostics(self):
        selected = item(flow([action("power_measure", target="value"), action("output")]))
        config, instruments = Mock(), provider()
        config.list_test_items.return_value = [selected]
        instruments.power_supply.return_value.measure_power.side_effect = RuntimeError("读取失败")
        result = TestExecutionService(config, instruments).execute_items(continue_on_error=True)[0]
        self.assertEqual(TestStatus.ERROR, result.status)
        self.assertEqual("error", result.metadata["workflow_trace"][-1]["status"])


class WorkflowMethodWidgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_all_six_expanded_templates_roundtrip_in_editor_and_keep_unique_output(self):
        for entry in builtin_methods():
            with self.subTest(method=entry["id"]):
                editor = WorkflowEditorDialog(entry["workflow"])
                try:
                    self.assertEqual(entry["workflow"], editor.build_workflow())
                    editor.add_action("output")
                    self.assertEqual(entry["workflow"], editor.build_workflow())
                    self.assertTrue(editor.validate_flow())
                finally:
                    editor.close()

    def test_call_method_from_dropdown_save_reload_and_keep_item_values_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            library = TestMethodLibrary(Path(directory) / "methods.yaml")
            config = ProjectConfig(ProjectInfo("方法库测试"), [TestItem("A", {"steps": "testWorkflowSteps", "Workflow": flow([action("output")])}),
                TestItem("B", {"steps": "testWorkflowSteps", "Workflow": flow([action("output")])})])
            editor = ConfigEditorDialog(config, ["testWorkflowSteps"], "test.yaml", lambda _: None, method_library=library)
            self.addCleanup(editor.close)
            entry = next(entry for entry in library.entries() if entry["id"] == "builtin.testPNSteps")
            index = editor.ui.stepCombo.findData(editor._method_key(entry))
            editor.ui.stepCombo.setCurrentIndex(index)
            inputs = editor.findChild(WorkflowInputsWidget)
            inputs.editors["SSFreq"].setText("2000")
            editor.ui.itemList.setCurrentRow(1)
            editor.ui.stepCombo.setCurrentIndex(index)
            editor.ui.itemList.setCurrentRow(0)
            saved = editor.build_config()
            self.assertEqual(2000, saved.test_items[0].parameters["WorkflowInputs"]["SSFreq"])
            self.assertEqual({}, saved.test_items[1].parameters["WorkflowInputs"])
            self.assertEqual("testWorkflowSteps", saved.test_items[0].step)
            WorkflowTestStep().validate(saved.test_items[0])
            reopened = ConfigEditorDialog(saved, ["testWorkflowSteps"], "test.yaml", lambda _: None, method_library=library)
            self.addCleanup(reopened.close)
            self.assertEqual(editor._method_key(entry), reopened.ui.stepCombo.currentData())
            self.assertEqual("2000.0", reopened.findChild(WorkflowInputsWidget).editors["SSFreq"].text())

    def test_publish_in_editor_preserves_choice_and_channel_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            library = TestMethodLibrary(Path(directory) / "methods.yaml")
            editor = WorkflowEditorDialog(module_template("testPowerConsumptionSteps"), method_library=library)
            self.addCleanup(editor.close)
            editor.publish_method()
            self.assertIsNotNone(editor.saved_method)
            editor.publish_method()
            self.assertEqual(1, editor.saved_method["version"])
            widget = WorkflowInputsWidget()
            self.addCleanup(widget.close)
            widget.set_workflow(editor.saved_method["workflow"])
            self.assertEqual(4, widget.editors["PowerStatistic"].count())
            self.assertIsInstance(widget.editors["PowerChannels"], ChannelsInput)
            widget.editors["PowerChannels"].checkboxes[1].setChecked(True)
            self.assertEqual([1, 2], widget.raw_overrides()["PowerChannels"])

    def test_advanced_parameters_are_collapsed_and_expansion_resizes_project_row(self):
        with tempfile.TemporaryDirectory() as directory:
            library = TestMethodLibrary(Path(directory) / "methods.yaml")
            config = ProjectConfig(ProjectInfo("参数折叠"), [item(flow([action("output")]))])
            editor = ConfigEditorDialog(config, ["testWorkflowSteps"], "test.yaml", lambda _: None, method_library=library)
            self.addCleanup(editor.close)
            entry = next(entry for entry in library.entries() if entry["id"] == "builtin.testGainSteps")
            editor.ui.stepCombo.setCurrentIndex(editor.ui.stepCombo.findData(editor._method_key(entry)))
            widget = editor.findChild(WorkflowInputsWidget)
            row = next(row for row in range(editor.ui.parameterTable.rowCount()) if editor.ui.parameterTable.cellWidget(row, 1) is widget)
            collapsed = editor.ui.parameterTable.rowHeight(row)
            self.assertTrue(widget.advanced_pane.isHidden())
            widget.advanced_toggle.setChecked(True)
            self.assertGreater(editor.ui.parameterTable.rowHeight(row), collapsed)
            self.assertFalse(widget.advanced_pane.isHidden())
            widget.editors["PresetTime"].setText("0.4")
            widget.advanced_toggle.setChecked(False)
            self.assertEqual(.4, widget.raw_overrides()["PresetTime"])

    def test_phase_noise_and_custom_result_columns_persist_and_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            config_service = ConfigService(YamlConfigRepository())
            config_service.load(Path(__file__).parent / "../configs/examples/project.example.yaml")
            selected = TestItem("PNFlow", {"name": "自定义相噪", "steps": "testWorkflowSteps", "Workflow": module_template("testPNSteps")})
            config = ProjectConfig(ProjectInfo("流程多列测试"), [selected])
            config_service.replace_current_config(config)
            repository = SqliteTestDataRepository(Path(directory) / "results.sqlite3")
            window = MainWindow(config_service, test_data_repository=repository)
            try:
                window.load_project_config(config)
                self.assertEqual(4, window.ui.tableWidget.columnCount())
                row = window._ensure_pn_row("001")
                window._active_pn = "001"
                result = WorkflowTestStep().execute(selected, TestExecutionContext(provider(), sleep=lambda _: None))
                window._write_test_result(row, selected, result)
                self.assertEqual(["-65", "-75", "-85", "-95"], [window.ui.tableWidget.item(row, column).text() for column in range(4)])
                window.load_project_config(config)
                self.assertEqual("-85", window.ui.tableWidget.item(0, 2).text())
                attempts = repository.load_attempts(window._project_storage_key, "001")
                self.assertEqual(4, len(attempts[0].cells))
                self.assertIn("workflow_trace", attempts[0].trace.result_json)
                # 同样的通用列机制支持用户声明的结果列及逐列判定。
                custom = item(flow([action("record", key="low", expression="7", judge=True, minimum="0", maximum="5"),
                    action("record", key="high", expression="9", unit="V"), action("output", expression="9")]))
                config = ProjectConfig(ProjectInfo("具名列测试"), [custom])
                config_service.replace_current_config(config)
                window.load_project_config(config)
                row = window._ensure_pn_row("002")
                window._active_pn = "002"
                result = WorkflowTestStep().execute(custom, TestExecutionContext(None))
                window._write_test_result(row, custom, result)
                self.assertEqual(["7", "9"], [window.ui.tableWidget.item(row, column).text() for column in range(2)])
                self.assertEqual({"Custom:low": "failed", "Custom:high": "measured"},
                    {cell.column_key: cell.status for cell in repository.load_rows(window._project_storage_key)[0].cells})
                window.load_project_config(config)
                self.assertEqual("7", window.ui.tableWidget.item(0, 0).text())
            finally:
                window.close()
                wait_until(lambda: window._shutdown_complete)
