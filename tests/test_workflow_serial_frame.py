"""HEX 帧字段布局、CRC、流程变量作用域和预览。"""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from autotesting.application.workflow_editing import clone_steps
from autotesting.application.workflow_expressions import ValueType
from autotesting.application.workflow_serial_frame import compile_frame, crc_value
from autotesting.application.workflow_test_step import validate_workflow
from autotesting.domain.models import ConfigurationError
from autotesting.presentation.windows.workflow_editor_window import WorkflowEditorDialog
from autotesting.presentation.windows.workflow_serial_frame_editor import _FrameDialog, _PreviewDialog
from tests.test_workflow_test_step import action, flow


class SerialFrameTest(unittest.TestCase):
    def test_crc_presets_match_check_values(self):
        for algorithm, expected in (("CRC-8/SMBUS", 0xF4), ("CRC-16/MODBUS", 0x4B37),
                                    ("CRC-16/CCITT-FALSE", 0x29B1), ("CRC-16/XMODEM", 0x31C3),
                                    ("CRC-32/ISO-HDLC", 0xCBF43926)):
            with self.subTest(algorithm=algorithm):
                self.assertEqual(expected, crc_value(b"123456789", algorithm))

    def test_crc_can_precede_its_coverage_and_repeated_fields(self):
        config = {"template": "AA {校验} {数值} {数值} 55", "fields": {
            "校验": {"kind": "crc", "algorithm": "CRC-8/SMBUS", "byteorder": "big", "start": 3, "end": 4},
            "数值": {"kind": "value", "expression": "reading", "width": 1, "byteorder": "little"},
        }}
        symbols = {"reading": ValueType("number")}
        plan = compile_frame(config, symbols)
        payload, _ = plan.render({"reading": 7})
        self.assertEqual(bytes.fromhex("AA 7E 07 07 55"), payload)
        for reading in (-1, 256, 1.5, float("nan")):
            with self.subTest(reading=reading), self.assertRaises(ConfigurationError):
                plan.render({"reading": reading})
        config["fields"]["校验"]["start"] = 2
        with self.assertRaisesRegex(ConfigurationError, "包含 CRC 字节"):
            compile_frame(config, symbols)

    def test_validation_and_copy_resolve_variable_references_in_frame_fields(self):
        calculate = action("set", target="reading", expression="7")
        send = action("serial_frame", frame={"template": "{reading}", "fields": {
            "reading": {"kind": "value", "expression": "reading + 1", "width": 1, "byteorder": "big"},
        }})
        original = flow([calculate, send, action("output", expression="reading")])
        validate_workflow(original)
        with self.assertRaisesRegex(ConfigurationError, "reading"):
            validate_workflow(flow([send, calculate, action("output", expression="reading")]))
        copied, _ = clone_steps([calculate, send], original, {})
        self.assertEqual("{reading}", copied[1]["frame"]["template"])
        self.assertEqual(copied[0]["target"] + " + 1", copied[1]["frame"]["fields"]["reading"]["expression"])


class SerialFrameEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_editor_binds_prior_reading_previews_and_saves_frame(self):
        workflow = flow([action("analyzer_peak", target="power"), action("output", expression="power")])
        editor = WorkflowEditorDialog(workflow)
        self.addCleanup(editor.close)
        editor.add_action("serial_frame")
        widget = editor._fields["frame"]
        dialog = _FrameDialog(widget.value(), widget.symbols, widget.labels, widget.inputs, widget)
        self.addCleanup(dialog.close)
        dialog.template.setText("AA {帧长} 30 21 {参数1} 07 {CRC} 55")
        self.assertTrue(dialog._sync_fields())
        field = dialog.editors["参数1"]
        field.width.setValue(2)
        field.signed.setChecked(True)
        field.source.setText("round(power * 100)")
        crc = dialog.editors["CRC"]
        crc.algorithm.setCurrentText("CRC-16/XMODEM")
        crc.order.setCurrentIndex(crc.order.findData("big"))

        config, plan = dialog._compile()
        preview = _PreviewDialog(plan, widget.symbols, widget.labels, dialog)
        self.addCleanup(preview.close)
        preview.samples["power"].setText("-18.43")
        preview._generate()
        self.assertIn("AA 0A 30 21 CD F8 07 73 7E 55", preview.output.toPlainText())
        dialog._save()
        widget._value = dialog.config
        self.assertEqual(config, editor.build_workflow()["steps"][1]["frame"])
