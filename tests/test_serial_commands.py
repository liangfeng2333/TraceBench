"""测试项串口指令的十六进制语法及批量拆分。"""

import unittest

from autotesting.domain.models import ConfigurationError, TestItem, parse_serial_commands


class SerialCommandsTest(unittest.TestCase):
    def test_multiline_list_and_semicolon_forms_preserve_raw_bytes_and_order(self):
        expected = (b"\xaa\x03\x01\xee", b"\x00\xff")
        for value in ("aa 03 01 ee\r\n\n00 FF", "AA0301EE; 00ff", "AA 03 01 EE；00 FF",
                      ["AA 03 01 EE", "00 FF"], ["AA 03 01 EE\n00 FF"]):
            with self.subTest(value=value):
                self.assertEqual(expected, parse_serial_commands(value))

    def test_absent_empty_and_blank_instructions_are_no_ops(self):
        for value in (None, "", " \n\t", [], ["", " "]):
            self.assertEqual((), parse_serial_commands(value))
        self.assertNotIn("BeforeTestCommands", TestItem("old", {"steps": "testGainSteps"}).parameters)

    def test_invalid_hex_and_non_text_commands_are_rejected_with_item_and_parameter(self):
        for key in ("BeforeTestCommands", "AfterTestCommands"):
            for value in ("AA 0 EE", "AA GG", "0xAA", 123, True, [123], {"value": "AA"}):
                with self.subTest(key=key, value=value), self.assertRaises(ConfigurationError) as error:
                    TestItem("Gain1", {key: value})
                self.assertIn("Gain1", str(error.exception))
                self.assertIn(key, str(error.exception))
