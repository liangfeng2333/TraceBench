"""仪器连接窗口行为测试，不访问真实硬件。"""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from autotesting.application.instrument_connection_service import InstrumentConnectionService
from autotesting.presentation.windows.instrument_connection_window import InstrumentConnectionWindow
from tests.test_instrument_connection_service import FakeConnector
from tests.qt_helpers import wait_until


class InstrumentConnectionWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.connector = FakeConnector()
        self.service = InstrumentConnectionService(self.connector)
        self.window = InstrumentConnectionWindow(self.service)

    def tearDown(self) -> None:
        self.window.close()
        wait_until(lambda: not self.window.is_busy)

    def test_connects_checked_instrument_and_displays_green_state(self) -> None:
        self.window.ui.CBSS.setChecked(True)
        self.window.ui.LESS.setText("192.168.10.10")
        self.window.ui.BTconnect.click()
        wait_until(lambda: not self.window.is_busy)

        self.assertTrue(self.service.state("signal_source").connected)
        self.assertIn("#008000", self.window.ui.CBSS.styleSheet())
        self.assertTrue(self.window.ui.LESS.isReadOnly())
        self.assertIn("192.168.10.10", self.window.ui.CBSS.toolTip())
        self.assertIn("控制指令集", self.window.ui.CBSS.toolTip())
        self.assertIn("#CC0000", self.window.ui.CBSA.styleSheet())

    def test_close_button_and_window_close_keep_connection(self) -> None:
        self.window.ui.CBSS.setChecked(True)
        self.window.ui.LESS.setText("192.168.10.10")
        self.window.connect_selected()
        wait_until(lambda: not self.window.is_busy)
        session = self.connector.sessions[0]

        self.window.ui.BTclose.click()
        self.qt_app.processEvents()
        self.assertTrue(self.service.state("signal_source").connected)
        self.assertFalse(session.closed)

        reopened = InstrumentConnectionWindow(self.service)
        self.assertIn("#008000", reopened.ui.CBSS.styleSheet())
        self.assertEqual("192.168.10.10", reopened.ui.LESS.text())
        reopened.close()
        self.qt_app.processEvents()
        self.assertTrue(self.service.state("signal_source").connected)
        self.assertFalse(session.closed)

    def test_disconnect_button_disconnects_only_checked_instrument(self) -> None:
        self.service.connect("signal_source", "192.168.10.10")
        self.service.connect("spectrum_analyzer", "192.168.10.20")
        self.window.refresh_states()
        self.window.ui.CBSS.setChecked(True)
        self.window.ui.CBSA.setChecked(False)

        self.window.ui.BTdisconnect.click()
        wait_until(lambda: not self.window.is_busy)

        self.assertFalse(self.service.state("signal_source").connected)
        self.assertTrue(self.service.state("spectrum_analyzer").connected)
        self.assertIn("#CC0000", self.window.ui.CBSS.styleSheet())
        self.assertFalse(self.window.ui.LESS.isReadOnly())


if __name__ == "__main__":
    unittest.main()
