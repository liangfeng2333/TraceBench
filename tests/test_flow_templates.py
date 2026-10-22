"""流程算法独立性、编辑生效、边界扫描和异常清理。"""

import unittest
from contextlib import ExitStack
from unittest.mock import patch

import yaml

from autotesting.application.method_templates import builtin_methods, module_template
from autotesting.application.workflow_modules import module_step, walk_nodes, workflow_columns
from autotesting.application.workflow_schema import new_action
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow
from autotesting.application.rf_test_steps import GainTestStep, TestExecutionContext, TestExecutionError
from autotesting.domain.models import ConfigurationError, TestItem
from drivers.scpi_instrument import SpectrumMarker
from tests.test_workflow_methods import provider, previous_results
from tests.test_workflow_test_step import item


class FlowTemplateTest(unittest.TestCase):
    def execute(self, workflow, values=None, instruments=None):
        return WorkflowTestStep().execute(item(workflow, WorkflowInputs=values or {}), TestExecutionContext(
            instruments or provider(), results_by_id=previous_results(), sleep=lambda _: None))

    def test_six_portable_snapshots_run_without_calling_legacy_execute(self):
        entries = builtin_methods()
        with ExitStack() as stack:
            for entry in entries:
                method = entry['id'].split('.', 1)[1]
                stack.enter_context(patch.object(type(module_step(method)), 'execute', side_effect=AssertionError('旧算法被调用')))
            stack.enter_context(patch('autotesting.application.method_templates.module_template', side_effect=AssertionError('访问模板文件')))
            for entry in entries:
                with self.subTest(method=entry['id']):
                    workflow = yaml.safe_load(yaml.safe_dump(entry['workflow'], allow_unicode=True))
                    self.assertNotIn('module', {node['action'] for node in walk_nodes(workflow)})
                    self.assertTrue(self.execute(workflow).measurements)

    def test_editing_each_algorithm_changes_its_execution(self):
        workflow = module_template('testGainSteps')
        node = next(n for n in walk_nodes(workflow) if n['action'] == 'set' and n['target'] == 'gain')
        node['expression'] += ' + 2'
        self.assertEqual(37, self.execute(workflow).value)

        workflow = module_template('testDeltSteps')
        workflow['steps'][-1]['expression'] = 'mean(gains)'
        self.assertEqual(31, self.execute(workflow).value)

        workflow = module_template('testPNSteps')
        workflow['steps'][-1]['expression'] = 'min(margins)'
        self.assertEqual(-5, self.execute(workflow, {'PNPoints': [{'offset_hz':o,'mode':'maximum','minimum':-120,'maximum':v} for o,v in zip([100,1000,10000,100000],[-60,-80,-80,-90])]}).value)

        workflow = module_template('testPowerSteps')
        stop = next(n for n in walk_nodes(workflow) if n['action'] == 'if' and 'SaturationDeltaDb' in n['condition'])
        stop['condition'] = 'scanIndex > 0 and increment < 0'
        result = self.execute(workflow, {'SSStopPow': -39})
        self.assertEqual(3, len(result.measurements))
        self.assertFalse(result.metadata['saturation_detected'])
        self.assertIsNone(result.metadata['saturation_delta_db'])

        workflow = module_template('testIMDSteps')
        stop = next(n for n in walk_nodes(workflow) if n['action'] == 'if' and 'IMDTargetPower' in n['condition'])
        stop['condition'] = 'fundamental >= -6 or sourcePower >= SSStopPow'
        self.assertEqual(2, len(self.execute(workflow, {'SSStopPow': -39}).measurements))

        workflow = module_template('testPowerConsumptionSteps')
        node=next(n for n in walk_nodes(workflow) if n['action']=='statistic' and n['target']=='total')
        node['mode']='maximum'
        self.assertEqual(4, self.execute(workflow).value)

    def test_full_1001_point_scan_and_non_divisible_stop_match_original_grid(self):
        workflow = module_template('testPowerSteps')
        instruments = provider()
        instruments.spectrum_analyzer.return_value.peak_marker.side_effect = [SpectrumMarker(29e9, n) for n in range(1001)]
        result = self.execute(workflow, {'SSStartPow': -40, 'SSStopPow': -30, 'SSPowStep': .01}, instruments)
        self.assertEqual(1001, len(result.measurements))
        self.assertEqual(1000, result.value)
        self.assertFalse(result.metadata['saturation_detected'])
        self.assertIsNone(result.measurements[0].metadata['output_increment_db'])
        self.assertIsNone(result.metadata['saturation_delta_db'])
        instruments = provider()
        instruments.spectrum_analyzer.return_value.peak_marker.side_effect = [SpectrumMarker(29e9, n) for n in range(3)]
        result = self.execute(workflow, {'SSStartPow': -40, 'SSStopPow': -38.9, 'SSPowStep': .5}, instruments)
        self.assertEqual([-40, -39.5, -39], [p.metadata['source_power_dbm'] for p in result.measurements])

    def test_imd_includes_clamped_stop_and_uses_marker_side_for_delta(self):
        workflow = module_template('testIMDSteps')
        instruments = provider()
        result = self.execute(workflow, {'SSStopPow': -38.9}, instruments)
        self.assertEqual([-40, -39.5, -39, -38.9], [p.metadata['source_power_dbm'] for p in result.measurements[:-1]])
        instruments.spectrum_analyzer.return_value.delta_marker_at_offset.assert_called_once_with(-1000000)

    def test_cleanup_attempts_rf_off_even_when_restore_mode_fails(self):
        instruments = provider()
        instruments.spectrum_analyzer.return_value.read_phase_noise_marker.side_effect = RuntimeError('读取失败')
        instruments.spectrum_analyzer.return_value.select_spectrum_analyzer.side_effect = RuntimeError('模式恢复失败')
        with self.assertLogs('autotesting.application.workflow_test_step', level='WARNING'):
            with self.assertRaisesRegex(TestExecutionError, '读取失败') as caught:
                self.execute(module_template('testPNSteps'), instruments=instruments)
        instruments.signal_source.return_value.set_modulation_output.assert_called_with(False)
        instruments.signal_source.return_value.set_output.assert_called_with(False)
        self.assertTrue(any(e['status'] == 'error' and 'cleanup.' in e['step'] for e in caught.exception.workflow_metadata['workflow_trace']))

    def test_invalid_template_inputs_and_cleanup_fail_before_instrument_access(self):
        for method, values in (
            ('testPNSteps', {'PNOffsetsHz': [100], 'idealValue': [-60, -70]}),
            ('testPowerSteps', {'SSPowStep': 0}),
            ('testPowerConsumptionSteps', {'PowerChannels': []}),
            ('testGainSteps', {'GainPoints': [{'SSFreq': False}]}),
        ):
            with self.subTest(method=method):
                instruments = provider()
                with self.assertRaises(ConfigurationError):
                    validate_workflow(module_template(method), values)
                self.assertEqual([], instruments.mock_calls)
        workflow = module_template('testGainSteps')
        workflow['cleanup'][-1]['enabled'] = True
        with self.assertRaises(ConfigurationError):
            validate_workflow(workflow)

    def test_columns_follow_snapshot_input_values(self):
        workflow = module_template('testPNSteps')
        selected = item(workflow, WorkflowInputs={'PNPoints':[{'offset_hz':200,'mode':'maximum','minimum':-120,'maximum':-60},{'offset_hz':2000,'mode':'maximum','minimum':-120,'maximum':-70}]})
        columns = workflow_columns(selected)
        self.assertEqual([200, 2000], [c[3] for c in columns])
        self.assertEqual(['result_column_pn', 'result_column_pn'], [c[2] for c in columns])

    def test_named_columns_are_not_duplicated_or_counted_as_phase_noise_offsets(self):
        workflow = module_template('testPNSteps')
        workflow['steps'].insert(-1, {**new_action('record'), 'key': 'extra', 'expression': '1'})
        result = self.execute(workflow)
        self.assertEqual(5, len(result.measurements))
        self.assertEqual(4, len(result.expected))
        self.assertTrue(result.passed)

    def test_duplicate_channels_are_sampled_and_reported_once(self):
        result = self.execute(module_template('testPowerConsumptionSteps'), {'PowerChannels': [1, 1]})
        self.assertEqual(1, len(result.measurements))
        self.assertEqual([1], result.metadata['channels'])

    def test_legacy_bandwidth_inheritance_and_numeric_strings_keep_original_behavior(self):
        for bandwidth, point, automatic in (
            ({'SARBWAuto': True}, {'SARBWHz': '10000'}, True),
            ({'SARBWAuto': False}, {}, True),
            ({}, {'SARBWHz': '10000'}, False),
        ):
            with self.subTest(bandwidth=bandwidth, point=point):
                instruments = provider()
                selected = TestItem('Gain', {'steps': 'testGainSteps', 'SSFreq': '1400', 'SSPow': '-40',
                    'SAMidFreq': '29000', 'SASpan': '5', 'SARLEV': '20', 'idealValue': '25',
                    'LimitMode': 'MINIMUM', 'GainPoints': [point], **bandwidth})
                result = GainTestStep().execute(selected, TestExecutionContext(instruments, sleep=lambda _: None))
                self.assertEqual(35, result.value)
                analyzer = instruments.spectrum_analyzer.return_value
                if automatic:
                    analyzer.set_resolution_bandwidth_hz.assert_called_with(1, auto=True)
                else:
                    analyzer.set_resolution_bandwidth_hz.assert_called_with(10000)
