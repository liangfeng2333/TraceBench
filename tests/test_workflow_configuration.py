"""分类检索、专用步骤、表单引用、表格循环和清理的端到端验证。"""

import os
import unittest
from copy import deepcopy
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QDialog,QPlainTextEdit
from autotesting.application.method_templates import builtin_methods,module_template
from autotesting.application.rf_test_steps import TestExecutionContext,TestExecutionCancelled
from autotesting.application.workflow_expressions import Expression,ValueType
from autotesting.application.workflow_schema import ACTIONS,CATEGORIES,new_action,search_actions
from autotesting.application.workflow_test_step import WorkflowTestStep,validate_workflow,workflow_scope
from autotesting.application.workflow_modules import walk_nodes,workflow_columns
from autotesting.domain.models import ConfigurationError
from autotesting.presentation.windows.workflow_controls import ActionPicker,ValueEditor,ConditionEditor,RuleEditor,TableEditor
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from autotesting.presentation.windows.workflow_inputs_widget import WorkflowInputsWidget,ReferencesInput,ThresholdInput
from tests.test_workflow_methods import provider,previous_results
from tests.test_workflow_test_step import action,flow,item


class WorkflowConfigurationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def run_flow(self,w,values=None):
        return WorkflowTestStep().execute(item(w,WorkflowInputs=values or {}),TestExecutionContext(provider(),results_by_id=previous_results(),sleep=lambda _:None))

    def test_catalog_is_categorized_searchable_and_has_no_atomic_action(self):
        self.assertNotIn('instrument_call',ACTIONS)
        for category in CATEGORIES:self.assertTrue(search_actions(category=category),category)
        self.assertIn('analyzer_rbw',[key for key,_ in search_actions('RBW')])
        self.assertIn('power_measure',[key for key,_ in search_actions('功耗',category='电源')])
        self.assertNotIn('module',[key for key,_ in search_actions()])
        for entry in builtin_methods():
            self.assertFalse(any(ACTIONS[node['action']].hidden for node in walk_nodes(entry['workflow'])))

    def test_picker_filters_and_disables_break_outside_loop(self):
        dialog=ActionPicker('流程末尾',False);self.addCleanup(dialog.close)
        dialog.search.setText('退出循环')
        self.assertEqual(1,dialog.results.count())
        self.assertFalse(dialog.results.item(0).flags()&Qt.ItemFlag.ItemIsEnabled)
        dialog.choose();self.assertNotEqual(QDialog.DialogCode.Accepted,dialog.result())
        dialog=ActionPicker('扫描 → 循环体',True);self.addCleanup(dialog.close)
        dialog.search.setText('退出循环');dialog.choose()
        self.assertEqual('break',dialog.selected_action)

    def test_named_power_sampling_can_be_configured_in_both_flow_editors(self):
        source = flow([action("power_sample"), action("output", expression="1")])
        editor = WorkflowEditorDialog(source)
        self.addCleanup(editor.close)
        editor.tree.setCurrentItem(editor._items["1"])
        editor._fields["point"].setText("带载")
        editor._fields["channels"].fixed.setText("1, 2")
        editor._fields["count"].setText("3")
        sample = editor.build_workflow()["steps"][0]
        self.assertEqual(("带载", [1, 2], "3"), (sample["point"], sample["channels"], sample["count"]))

        editor = WorkflowEditorDialog(module_template("testPowerConsumptionSteps"))
        self.addCleanup(editor.close)
        editor.tree.setCurrentItem(editor._items["1.body.1"])
        editor._fields["parameters"].power_point.fixed.setText(sample["point"])
        collect = editor.build_workflow()["steps"][0]["body"][0]
        self.assertEqual("带载", collect["parameters"]["PowerSamplePoint"])

    def test_value_sources_use_labels_units_and_typed_references(self):
        symbols={'freq':ValueType('number'),'peak':ValueType('number'),'enabled':ValueType('boolean')}
        editor=ValueEditor('1400',symbols,{'freq':'输入频率','peak':'峰值功率'},{'freq'},unit='MHz')
        self.addCleanup(editor.close)
        editor.fixed.setText('1.4');editor.unit.setCurrentText('GHz')
        self.assertEqual(1400,float(editor.value()))
        editor.setValue('freq');self.assertEqual('输入频率',editor.reference.currentText());self.assertEqual('freq',editor.value())
        editor.setValue('peak');self.assertEqual('步骤结果',editor.mode.currentText())
        self.assertNotIn('enabled',[editor.reference.itemData(i) for i in range(editor.reference.count())])

    def test_condition_and_rule_forms_produce_valid_executable_rules(self):
        symbols={'power':ValueType('number')}
        editor=ConditionEditor('power >= 25',symbols,{'power':'输出功率'},set());self.addCleanup(editor.close)
        self.assertEqual('power >= 25',editor.text())
        editor.rows[0][3].fixed.setText('30')
        self.assertFalse(Expression(editor.text(),symbols).evaluate({'power':29}))
        rule=RuleEditor({},symbols,{},set());self.addCleanup(rule.close)
        rule.mode.fixed.setCurrentIndex(rule.mode.fixed.findData('inside'));rule.lower.fixed.setText('20');rule.upper.fixed.setText('30')
        from autotesting.application.workflow_primitives import bounds
        self.assertEqual(('inside',20,30),bounds(rule.value()))
        boolean=ConditionEditor('enabled',{'enabled':ValueType('boolean')},{'enabled':'自动带宽'},{'enabled'})
        self.addCleanup(boolean.close);self.assertEqual(0,boolean.mode.currentIndex())
        boolean.rows[0][2].setCurrentIndex(boolean.rows[0][2].findData('is_false'))
        self.assertTrue(Expression(boolean.text(),{'enabled':ValueType('boolean')}).evaluate({'enabled':False}))

    def test_numeric_result_rule_explains_empty_modes_and_binds_numeric_threshold(self):
        w=flow([action('result',expression='finP1dB',unit='dBm')],{'finP1dB':28},
            inputs=[{'name':'idealValue','label':'预期值','type':'number','default':26}])
        editor=WorkflowEditorDialog(w);self.addCleanup(editor.close)
        editor.tree.setCurrentItem(editor._items['1'])
        rule=editor._fields['parameters']
        for mode,label in (('input','流程参数'),('result','步骤结果')):
            rule.mode.mode.setCurrentIndex(rule.mode.mode.findData(mode))
            self.assertEqual(0,rule.mode.reference.count())
            self.assertFalse(rule.mode.reference.isEnabled())
            self.assertIn(label,rule.mode.reference.placeholderText())
            self.assertIn('文本类型'+label,rule.mode.feedback.text())
        rule.mode.mode.setCurrentIndex(0)
        rule.mode.fixed.setCurrentIndex(rule.mode.fixed.findData('minimum'))
        rule.lower.setValue('${idealValue}')
        saved=editor.build_workflow()
        self.assertEqual('${idealValue}',saved['steps'][0]['parameters']['minimum'])
        validate_workflow(saved)
        self.assertTrue(self.run_flow(saved).passed)
        self.assertFalse(self.run_flow(saved,{'idealValue':30}).passed)

    def test_rule_mode_accepts_text_sources_and_clears_empty_source_feedback(self):
        from autotesting.application.workflow_modules import resolve_parameters
        from autotesting.application.workflow_primitives import bounds
        symbols={'limitMode':ValueType('text'),'point_mode':ValueType('text'),'threshold':ValueType('number')}
        rule=RuleEditor({},symbols,{'limitMode':'判定规则','point_mode':'当前测量点判定方式'},
            {'limitMode','threshold'})
        self.addCleanup(rule.close)
        for name,label in (('limitMode','判定规则'),('point_mode','当前测量点判定方式')):
            rule.mode.setValue('${'+name+'}')
            self.assertTrue(rule.mode.reference.isEnabled())
            self.assertEqual([name],[rule.mode.reference.itemData(i) for i in range(rule.mode.reference.count())])
            self.assertEqual(label,rule.mode.reference.currentText())
            self.assertEqual('',rule.mode.feedback.text())
            self.assertEqual('${'+name+'}',rule.value()['mode'])
            resolved=resolve_parameters(rule.value(),{name:'minimum'})
            self.assertEqual(('minimum',0, None),bounds(resolved))

    def test_table_editor_pastes_typed_rows_and_keeps_inherited_gain_values(self):
        w=module_template('testGainSteps');spec=next(s for s in w['inputs'] if s['name']=='GainPoints')
        editor=TableEditor(spec,[]);self.addCleanup(editor.close)
        editor.add_row({'name':'测量点A','SSFreq':1500})
        values=editor.value();self.assertNotIn('SARBWAuto',values[0])
        result=self.run_flow(w,{'GainPoints':values,'SARBWAuto':False,'SARBWHz':10000})
        self.assertEqual('测量点A',result.measurements[0].name)
        self.assertEqual(1.5e9,result.measurements[0].metadata['input_frequency_hz'])
        spec=next(s for s in module_template('testPNSteps')['inputs'] if s['name']=='PNPoints')
        editor=TableEditor(spec,[]);self.addCleanup(editor.close)
        QApplication.clipboard().setText('200\t不超过\t-120\t-70\n2000\t位于区间\t-90\t-70')
        editor.paste();self.assertEqual(2,len(editor.value()))
        self.assertEqual('inside',editor.value()[1]['mode'])

    def test_copy_and_paste_follow_visible_columns_and_keep_invalid_rows_editable(self):
        spec=next(s for s in module_template('testGainSteps')['inputs'] if s['name']=='GainPoints')
        editor=TableEditor(spec,[]);self.addCleanup(editor.close)
        QApplication.clipboard().setText('高频点\t1500\t-35\t29000');editor.paste()
        row=editor.value()[0]
        self.assertEqual(29000,row['SAMidFreq']);self.assertNotIn('SSPathLoss',row)
        editor.table.selectRow(0);editor.copy();self.assertIn('高频点',QApplication.clipboard().text())
        self.assertEqual(4,len(QApplication.clipboard().text().split('\t')))
        editor.table.item(0,1).setText('未填频率')
        self.assertTrue(editor.error.isVisible() or not editor.error.isHidden())
        self.assertEqual('未填频率',editor.raw_value()[0]['SSFreq'])

    def test_table_scopes_columns_and_partial_bounds_validate_before_io(self):
        w=module_template('testPNSteps')
        invalid=[{'offset_hz':100,'mode':'inside','minimum':-60,'maximum':-80}]
        with self.assertRaises(ConfigurationError):validate_workflow(w,{'PNPoints':invalid})
        w=flow([action('source_preset'),action('analyzer_span',value='-1'),action('result')])
        with self.assertRaises(ConfigurationError):validate_workflow(w)
        w=module_template('testPNSteps');result=self.run_flow(w)
        self.assertFalse(any(key.startswith('pn_') for key in result.metadata['workflow_variables']))
        columns=workflow_columns(item(w))
        self.assertEqual(4,len(columns))
        self.assertEqual([100,1000,10000,100000],[point.metadata[columns[i][2]] for i,point in enumerate(result.measurements)])

    def test_loop_preview_and_runtime_agree_on_clamped_endpoint(self):
        w=flow([action('for_range',start='0',stop='1.1',step='.5',include_stop=True,variable='x',body=[action('append',target='values',expression='x')]),
            action('result',expression='last(values)')],{'values':[]})
        editor=WorkflowEditorDialog(w);self.addCleanup(editor.close)
        self.assertIn('4',editor.range_preview.text())
        result=self.run_flow(w);self.assertEqual([0,.5,1,1.1],result.metadata['workflow_variables']['values'])

    def test_step_titles_do_not_change_references_and_groups_default_to_collapsed(self):
        w=module_template('testGainSteps');editor=WorkflowEditorDialog(w);self.addCleanup(editor.close)
        self.assertFalse(editor._items['1'].isExpanded())
        selected=next(entry for entry in editor._items.values() if entry.node['action']=='analyzer_peak')
        original=selected.node['target'];editor.tree.setCurrentItem(selected);editor._title_edit.setText('输出峰值')
        saved=editor.build_workflow();peak=next(n for n in walk_nodes(saved) if n['action']=='analyzer_peak')
        self.assertEqual(original,peak['target']);self.assertEqual('输出峰值',peak['title'])
        self.assertEqual(35,self.run_flow(saved).value)

    def test_p1db_limits(self):
        from drivers.scpi_instrument import SpectrumMarker

        def scan(readings, powers, force=False, stop=-18, target=0):
            instruments = provider()
            analyzer = instruments.spectrum_analyzer.return_value
            analyzer.peak_marker.side_effect = [SpectrumMarker(1e9, x) for x in readings]
            values = dict(startInPower=-30, stopInPower=stop, stopOutPower=20,
                          forcePush=force, idealValue=target)
            result = WorkflowTestStep().execute(
                item(module_template("testP1dB"), WorkflowInputs=values),
                TestExecutionContext(instruments, sleep=lambda _: None))
            calls = instruments.signal_source.return_value.set_power_dbm.call_args_list
            self.assertEqual(powers, [c.args[0] for c in calls])
            self.assertEqual(len(readings), analyzer.peak_marker.call_count)
            return result

        for readings, powers in [([21], [-30]), ([10, 20], [-30, -20]),
                                 ([0, 10, 20], [-30, -20, -29]),
                                 ([0, 10, 1, 11, 2, 12], [-30, -20, -29, -19, -28, -18])]:
            for force in (False, True):
                result = scan(readings, powers, force, target=30)
                self.assertTrue(result.passed)
                self.assertEqual(readings[-1], result.value)
                self.assertFalse(result.metadata["p1db_found"])
        compressed = scan([0, 9], [-30, -20], target=15)
        self.assertFalse(compressed.passed)
        self.assertTrue(compressed.metadata["p1db_found"])
        self.assertEqual(20, scan([11, 20], [-30, -20], True).value)
        self.assertEqual(9, scan([0, 9], [-30, -20]).value)
        full = [-30, -20, -29, -19, -28, -18]
        self.assertEqual(9, scan([0, 9, 1, 10, 2, 11], full, True).value)
        self.assertEqual(9, scan([0, 9], [-30, -20], True, -20).value)

    def test_ideal_value_respects_declared_choices(self):
        editor = WorkflowInputsWidget()
        self.addCleanup(editor.close)
        spec = dict(name="idealValue", label="Target", type="number", default=0,
                    choices=[dict(label="Zero", value=0), dict(label="Ten", value=10)])
        editor.set_workflow({"inputs": [spec]})
        target = editor.editors["idealValue"]
        target.setCurrentIndex(1)
        self.assertEqual({"idealValue": 10}, editor.raw_overrides())
        target.setCurrentIndex(0)
        self.assertEqual({}, editor.raw_overrides())

    def test_input_controls_use_point_tables_dependency_checklists_and_interval_fields(self):
        w=module_template('testPowerConsumptionSteps');editor=WorkflowInputsWidget(references=[('Gain1','增益点1'),('Gain2','增益点2')]);self.addCleanup(editor.close)
        editor.set_workflow(w);self.assertIsInstance(editor.editors['CalcItem'],ReferencesInput)
        editor=WorkflowInputsWidget();self.addCleanup(editor.close);editor.set_workflow(module_template('testGainSteps'))
        self.assertIsInstance(editor.editors['GainPoints'],TableEditor)
        target=editor.editors['idealValue'];self.assertIsInstance(target,ThresholdInput)
        editor.editors['LimitMode'].setCurrentIndex(editor.editors['LimitMode'].findData('inside'))
        target.lower.setText('30');target.upper.setText('40');self.assertEqual([30,40],editor.raw_overrides()['idealValue'])

    def test_stopping_runs_fixed_cleanup_without_changing_dc_output(self):
        instruments=provider();w=flow([action('source_output',enabled=True),action('stop',message='停止扫描'),action('result')])
        with self.assertRaises(TestExecutionCancelled):WorkflowTestStep().execute(item(w),TestExecutionContext(instruments))
        instruments.signal_source.return_value.set_output.assert_called_with(False)
        instruments.signal_source.return_value.set_modulation_output.assert_called_with(False)
        instruments.power_supply.assert_not_called()

    def test_every_template_can_be_edited_and_roundtripped_without_yaml(self):
        for entry in builtin_methods():
            editor=WorkflowEditorDialog(entry['workflow'])
            try:
                for path in list(editor._items):
                    node=editor._items[path]
                    editor.tree.setCurrentItem(node)
                    self.assertFalse(editor.properties.findChildren(QPlainTextEdit))
                self.assertEqual(entry['workflow'],editor.build_workflow())
            finally:editor.close()
