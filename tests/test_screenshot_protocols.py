"""共享 PNG/GIF 文件截图协议、自动识别和旧流程兼容。"""

import base64
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from autotesting.application.rf_test_steps import TestExecutionContext
from autotesting.application.workflow_test_step import WorkflowTestStep, validate_workflow
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.instrument_screenshot import screenshot_format, validate_screenshot
from drivers.scpi_instrument import InstrumentDriverError, InstrumentIdentity
from tests.test_instrument_drivers import FakeVisaResource
from tests.test_spectrum_steps import PNG
from tests.test_workflow_test_step import action, flow, item


GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")


def resource(model="E4440A", manufacturer="Agilent Technologies", image=GIF):
    visa = FakeVisaResource({"*IDN?": f"{manufacturer},{model},MY1,A.11.21",
        'MMEM:CAT? "C:\\"': '100,100000,"EXISTING.GIF,,100"',
        "MMEM:CDIR?": '"D:\\Users\\Instrument\\Documents"'})
    visa.query_binary_values = Mock(return_value=image)
    return visa


class ScreenshotProtocolTest(unittest.TestCase):
    def test_identifies_manufacturer_and_family_instead_of_single_letter(self):
        for maker, model, expected in (("Keysight Technologies", "N9020B", "png"),
                ("Agilent Technologies", "N9030A", "png"), ("Agilent Technologies", "E4440A", "gif"),
                ("HP", "E4407B", "gif"), ("Hewlett-Packard", "E4411B", "gif")):
            with self.subTest(model=model):
                self.assertEqual(expected, screenshot_format(InstrumentIdentity(maker, model)))
        for maker, model in (("Other", "N9030A"), ("Keysight", "N9320B"), ("Agilent", "E8251A")):
            with self.subTest(model=model), self.assertRaises(InstrumentDriverError):
                screenshot_format(InstrumentIdentity(maker, model))

    @patch("drivers.instrument_screenshot.time.sleep")
    def test_gif_uses_dos_filename_and_removes_only_its_new_file(self, _sleep):
        visa = resource()
        driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
        screenshot = driver.screenshot()
        self.assertEqual((GIF, "gif"), (screenshot.data, screenshot.extension))
        store, delete = visa.writes
        self.assertRegex(store, r'^MMEM:STOR:SCR "C:\\AT[A-F0-9]{6}\.GIF"$')
        self.assertEqual(store.removeprefix("MMEM:STOR:SCR "), delete.removeprefix("MMEM:DEL "))
        self.assertNotIn("MMEM:CDIR?", visa.queries)
        visa.query_binary_values.assert_called_once_with("MMEM:DATA? " + store.removeprefix("MMEM:STOR:SCR "),
            datatype="B", container=bytes, expect_termination=False)
        self.assertEqual(3000, visa.timeout)

    @patch("drivers.instrument_screenshot.time.sleep")
    def test_gif_filename_collision_does_not_overwrite_or_delete_existing_file(self, _sleep):
        visa = resource()
        visa.responses['MMEM:CAT? "C:\\"'] = '100,100000,"ATABCDEF.GIF,,100"'
        with patch("drivers.instrument_screenshot.uuid4", side_effect=[SimpleNamespace(hex="abcdef00"), SimpleNamespace(hex="12345600")]):
            SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa).screenshot()
        self.assertIn('MMEM:STOR:SCR "C:\\AT123456.GIF"', visa.writes)
        self.assertFalse(any("ATABCDEF" in command for command in visa.writes))

    @patch("drivers.instrument_screenshot.time.sleep")
    def test_manual_format_supports_unknown_model_and_auto_does_not_probe(self, _sleep):
        for image_format, data in (("png", PNG), ("gif", GIF)):
            visa = resource("UNKNOWN", "OTHER", data)
            driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
            with self.assertRaisesRegex(InstrumentDriverError, "选择 PNG 或 GIF"):
                driver.screenshot()
            self.assertEqual([], visa.writes)
            self.assertEqual(data, driver.screenshot(image_format=image_format).data)

    def test_image_signatures_and_actual_format_are_checked(self):
        self.assertEqual("gif", validate_screenshot(GIF, "gif").extension)
        self.assertEqual("png", validate_screenshot(PNG, "png").extension)
        for data, expected in ((GIF, "png"), (PNG, "gif"), (GIF[:-1], "gif"), (PNG[:-4], "png"), (b"bad", "png")):
            with self.subTest(expected=expected), self.assertRaises(InstrumentDriverError):
                validate_screenshot(data, expected)

    @patch("drivers.instrument_screenshot.time.sleep")
    def test_failed_gif_transfer_cleans_temporary_file_and_restores_timeout(self, _sleep):
        visa = resource()
        visa.query_binary_values.side_effect = TimeoutError("transfer timeout")
        with self.assertRaises(InstrumentDriverError):
            SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa).screenshot()
        self.assertTrue(visa.writes[-1].startswith("MMEM:DEL "))
        self.assertEqual(3000, visa.timeout)

    @patch("drivers.instrument_screenshot.time.sleep")
    def test_legacy_workflow_defaults_to_auto_and_saves_real_gif_extension(self, _sleep):
        with tempfile.TemporaryDirectory() as directory:
            node = action("analyzer_screenshot", directory=directory)
            node.pop("format")
            workflow = flow([node, action("result")], cleanup=[])
            original = deepcopy(workflow)
            validate_workflow(workflow)
            visa = resource()
            driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
            context = TestExecutionContext(SimpleNamespace(spectrum_analyzer=lambda: driver))
            result = WorkflowTestStep().execute(item(workflow), context)
            artifact = result.metadata["artifacts"][0]
            self.assertEqual("gif", artifact["type"])
            self.assertEqual(".gif", Path(artifact["path"]).suffix)
            self.assertEqual(GIF, Path(artifact["path"]).read_bytes())
            self.assertEqual(original, workflow)


if __name__ == "__main__":
    unittest.main()
