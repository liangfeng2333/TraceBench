"""检查冻结发布程序的默认数据、Qt 组件和独立网络通信。"""

from importlib.resources import files
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback


def _wait_for_window(application, predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while not predicate():
        application.app.processEvents()
        if time.monotonic() >= deadline:
            raise TimeoutError('等待窗口后台任务超时')
        time.sleep(.005)


def run_release_check(report_path):
    report_path = Path(report_path).resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = {'success': False, 'frozen': bool(getattr(sys, 'frozen', False)),
              'executable': sys.executable, 'python': sys.version}
    try:
        from autotesting import APP_NAME, __version__
        from autotesting.application.method_templates import builtin_methods, workflow_digest
        from autotesting.application.workflow_test_step import validate_workflow
        from autotesting.network_check import check_python_vxi11
        from autotesting.bootstrap import AutoTestingApplication
        from autotesting.application.result_curves import CurveValue, PNCurve, ResultCurves
        from autotesting.infrastructure.word_report_export import (
            REPORT_TEMPLATES_DIRECTORY, export_word_reports, load_report_template,
        )
        from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
        from autotesting.presentation.windows.result_curve_window import ResultCurveDialog
        from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog

        report['version'] = __version__
        entries = builtin_methods()
        assert len(entries) == 13
        assert any(entry['id'] == 'builtin.noiseFigure' for entry in entries)
        assert {e['id']: e['version'] for e in entries if e['version'] != 1} == {
            'builtin.testSweep': 2,
            'builtin.testSaveSpectrum': 2,
            'builtin.testScreenshot': 2,
            'builtin.testPowerWithConsumption': 8,
        }
        for entry in entries:
            validate_workflow(entry['workflow'])
        report['methods'] = [{'name': e['name'], 'version': e['version'],
                              'sha256': workflow_digest(e['workflow'])} for e in entries]
        # 人工指定无效厂商 DLL 仍必须能使用随包网络后端。
        old_library = os.environ.get('PYVISA_LIBRARY')
        os.environ['PYVISA_LIBRARY'] = 'C:/AutoTesting-Missing-VISA/visa64.dll'
        try:
            report['network'] = check_python_vxi11()
        finally:
            if old_library is None:
                os.environ.pop('PYVISA_LIBRARY', None)
            else:
                os.environ['PYVISA_LIBRARY'] = old_library
        if os.name == 'nt':
            import ctypes

            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
            kernel.GetModuleHandleW.restype = ctypes.c_void_p
            loaded = [name for name in ('visa32.dll', 'visa64.dll', 'nivisa64.dll')
                      if kernel.GetModuleHandleW(name)]
            assert not loaded, loaded
            report['loaded_vendor_visa_dlls'] = loaded
        old_data = os.environ.get('AUTOTESTING_DATA_DIR')
        with tempfile.TemporaryDirectory(prefix='release-check-', dir=report_path.parent) as directory:
            os.environ['AUTOTESTING_DATA_DIR'] = directory
            application = None
            try:
                report['word_templates'] = []
                for name in sorted(path.name for path in REPORT_TEMPLATES_DIRECTORY.glob("*.docx")):
                    template = load_report_template(REPORT_TEMPLATES_DIRECTORY / name)
                    assert '序列号' in template.keywords, name
                    output = Path(directory) / f'导出-{name}'
                    export_word_reports(template, {output: ({'序列号': 'release-check'},)})
                    assert '序列号' not in load_report_template(output).keywords, name
                    report['word_templates'].append(name)
                application = AutoTestingApplication([APP_NAME])
                _wait_for_window(application, lambda: not application.main_window.project_restore_pending, timeout=30)
                assert application.app.applicationDisplayName() == 'TraceBench'
                assert not application.app.windowIcon().pixmap(20, 20).isNull()
                seeded = Path(directory) / 'projects.yaml'
                original = seeded.read_bytes()
                resource = files('autotesting').joinpath('defaults').joinpath('projects.yaml')
                assert original == resource.read_bytes()
                projects = YamlConfigRepository().load_all(seeded)
                assert projects and application.config_service.configs == projects
                report['projects'] = [config.project.name for config in projects]
                assert application.main_window.ui.tableWidget.rowCount() == 0
                application.main_window.grab().save(str(report_path.with_suffix('.png')))
                checked = []
                for entry in entries:
                    editor = WorkflowEditorDialog(entry['workflow'])
                    try:
                        assert editor.build_workflow() == entry['workflow'], entry['name']
                        checked.append(entry['name'])
                    finally:
                        editor.close()
                        editor.deleteLater()
                report['workflow_editors'] = checked
                data = ResultCurves(('A', 'B', 'C'), (PNCurve('release-test', (
                    CurveValue(1, 'dB'), CurveValue(2, 'dB'), CurveValue(1.5, 'dB'))),))
                curve = ResultCurveDialog(data)
                curve.show()
                application.app.processEvents()
                assert curve.chart.series()
                curve.close()
                curve.deleteLater()
                application.main_window._toggle_serial_window(True)
                application.main_window._toggle_shortcut_window(True)
                application.app.processEvents()
                report['qt_widgets_charts_serialport'] = True
                from autotesting.default_data import initialize_default_projects

                initialize_default_projects(Path(directory))
                assert seeded.read_bytes() == original
            finally:
                if application is not None:
                    application.main_window.close()
                    _wait_for_window(application, lambda: application.main_window._shutdown_complete)
                    del application
                if old_data is None:
                    os.environ.pop('AUTOTESTING_DATA_DIR', None)
                else:
                    os.environ['AUTOTESTING_DATA_DIR'] = old_data
        report['success'] = True
    except Exception:
        report['error'] = traceback.format_exc()
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if report['success'] else 1
