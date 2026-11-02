"""N9030A 旧固件截图协议，覆盖传输、清理和超时恢复。"""

import unittest
from unittest.mock import Mock, patch

from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.keysight_n9030a import KeysightN9030A
from drivers.scpi_instrument import InstrumentDriverError
from tests.test_instrument_drivers import FakeVisaResource
from tests.test_spectrum_steps import PNG


class N9030AScreenshotTest(unittest.TestCase):
    def resource(self):
        visa = FakeVisaResource({"*IDN?": "Agilent Technologies,N9030A,MY1,A.14.54",
            "MMEM:CDIR?": '"D:\\Users\\Instrument\\Documents"'})
        visa.query_binary_values = Mock(return_value=PNG)
        return visa

    @patch("drivers.instrument_screenshot.time.sleep")
    def test_factory_selects_file_transfer_and_deletes_own_file(self, _sleep):
        visa = self.resource()
        driver = SupportedInstrumentDriverFactory().create("spectrum_analyzer", visa)
        self.assertIsInstance(driver, KeysightN9030A)
        screenshot = driver.screenshot()
        self.assertEqual(PNG, screenshot.data)
        self.assertEqual("png", screenshot.extension)
        self.assertEqual(3000, visa.timeout)
        self.assertEqual(2, len(visa.writes))
        store, delete = visa.writes
        self.assertTrue(store.startswith('MMEM:STOR:SCR "D:\\Users\\Instrument\\Documents\\autotesting_capture_'))
        self.assertEqual(store.removeprefix("MMEM:STOR:SCR "), delete.removeprefix("MMEM:DEL "))
        visa.query_binary_values.assert_called_once_with(
            "MMEM:DATA? " + store.removeprefix("MMEM:STOR:SCR "), datatype="B", container=bytes, expect_termination=False)
        self.assertEqual("spectrum_analyzer", SupportedInstrumentDriverFactory().identify_role(visa.responses["*IDN?"]))

    @patch("drivers.instrument_screenshot.time.sleep")
    def test_failure_still_deletes_temporary_file_and_restores_timeout(self, _sleep):
        for response in (PNG[:-3], TimeoutError("read timed out")):
            visa = self.resource()
            if isinstance(response, Exception):
                visa.query_binary_values.side_effect = response
            else:
                visa.query_binary_values.return_value = response
            with self.subTest(response=response), self.assertRaises(InstrumentDriverError):
                KeysightN9030A(visa).screenshot()
            self.assertEqual(3000, visa.timeout)
            self.assertTrue(visa.writes[-1].startswith("MMEM:DEL "))

    def test_invalid_directory_and_timeout_do_not_write_instrument_files(self):
        visa = self.resource()
        visa.responses["MMEM:CDIR?"] = 'bad";*RST'
        with self.assertRaises(InstrumentDriverError):
            KeysightN9030A(visa).screenshot()
        self.assertEqual([], visa.writes)
        self.assertEqual(3000, visa.timeout)
        for timeout in (0, -1, float("inf")):
            with self.assertRaises(InstrumentDriverError):
                KeysightN9030A(visa).screenshot(timeout)


if __name__ == "__main__":
    unittest.main()
