"""仪器连接窗口行为测试，不访问真实硬件。"""

import os
import unittest
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from autotesting.application.instrument_connection_service import InstrumentConnectionService
from autotesting.presentation.theme import STYLESHEET
from autotesting.presentation.windows.instrument_connection_window import InstrumentConnectionWindow
from tests.test_instrument_connection_service import FakeConnector
from tests.qt_helpers import wait_until
from autotesting.domain.instrument_discovery import DiscoveredInstrument, InstrumentScanResult
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from tests.test_instrument_factory import FakeConnector as DriverConnector
from tests.test_instrument_drivers import FakeVisaResource
from tests.test_scpi_type_probe import ProbeManager
from drivers.pyvisa_connector import PyVisaInstrumentConnector
from drivers.vxi11_discovery import NetworkDiscoveryResult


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

    def test_failed_disconnect_restores_controls_and_allows_reconnect(self):
        self.service.connect("signal_source", "192.168.1.10")
        self.service.connect("spectrum_analyzer", "192.168.1.20")
        self.window.refresh_states()
        self.window.ui.CBSS.setChecked(True)
        self.window.ui.CBSA.setChecked(True)
        with patch.object(self.service.session("signal_source"), "close", side_effect=OSError("close failed")), patch(
            "autotesting.presentation.windows.instrument_connection_window.QMessageBox.warning"
        ) as warning:
            self.window.disconnect_selected()
            wait_until(lambda: not self.window.is_busy)
        warning.assert_called_once()
        for checkbox, edit in ((self.window.ui.CBSS, self.window.ui.LESS), (self.window.ui.CBSA, self.window.ui.LESA)):
            self.assertIn("#CC0000", checkbox.styleSheet())
            self.assertTrue(checkbox.isEnabled())
            self.assertFalse(edit.isReadOnly())
        self.assertTrue(self.window.ui.BTconnect.isEnabled())
        self.window.ui.LESS.setText("192.168.1.11")
        self.window.connect_selected()
        wait_until(lambda: not self.window.is_busy)
        self.assertEqual("192.168.1.11", self.service.state("signal_source").address)
        self.assertTrue(self.service.state("signal_source").connected)

    def test_scan_fills_addresses_by_type_without_connecting_or_changing_selection(self):
        result = InstrumentScanResult((
            DiscoveredInstrument("192.168.1.10", "Agilent,E8251A,1,1", "signal_source"),
            DiscoveredInstrument("192.168.1.11", "Keysight,N9020A,2,1", "spectrum_analyzer"),
            DiscoveredInstrument("192.168.1.12", "OTHER,UNKNOWN,3,1"),
        ))
        self.window.ui.CBPS.setChecked(True)
        with patch.object(self.service, "scan", return_value=result):
            self.window.ui.BTscan.click()
            wait_until(lambda: not self.window.is_busy)
        self.assertEqual("192.168.1.10", self.window.ui.LESS.text())
        self.assertEqual("192.168.1.11", self.window.ui.LESA.text())
        self.assertEqual("", self.window.ui.LEPS.text())
        self.assertEqual("E8251A", self.window.ui.ModelSS.text())
        self.assertEqual("N9020A", self.window.ui.ModelSA.text())
        self.assertEqual("未识别", self.window.ui.ModelPS.text())
        self.assertEqual("Agilent,E8251A,1,1", self.window.ui.ModelSS.toolTip())
        self.assertTrue(self.window.ui.CBPS.isChecked())
        self.assertFalse(self.window.ui.CBSS.isChecked())
        self.assertEqual([], self.connector.connect_calls)
        self.assertIn("UNKNOWN", self.window.ui.scanStatus.toPlainText())
        self.assertTrue(self.window.ui.BTscan.isEnabled())

        # 手动使用已扫描的未知类型设备，也能按 IP 显示其真实型号。
        self.window.ui.LEPS.setText("192.168.1.12")
        self.assertEqual("UNKNOWN", self.window.ui.ModelPS.text())
        self.window.ui.LESS.setText("192.168.1.99")
        self.assertEqual("未识别", self.window.ui.ModelSS.text())
        self.assertNotIn("E8251A", self.window.ui.ModelSS.toolTip())
        self.window.ui.LESS.setText("192.168.1.10")
        self.assertEqual("E8251A", self.window.ui.ModelSS.text())

    def test_connected_model_uses_real_identity_and_is_restored_when_reopened(self):
        self.window.close()
        self.service = InstrumentConnectionService(
            DriverConnector(FakeVisaResource({"*IDN?": "OTHER,SG-1000,ID1,1"})),
            SupportedInstrumentDriverFactory(),
        )
        self.window = InstrumentConnectionWindow(self.service)
        self.window.ui.CBSS.setChecked(True)
        self.window.ui.LESS.setText("192.168.1.10")
        self.window.connect_selected()
        wait_until(lambda: not self.window.is_busy)
        self.assertEqual("SG-1000", self.window.ui.ModelSS.text())
        self.assertEqual("OTHER,SG-1000,ID1,1", self.window.ui.ModelSS.toolTip())
        self.window._apply_scan_result(InstrumentScanResult())
        self.assertIn("已连接仪器", self.window.ui.scanStatus.toPlainText())
        self.assertIn("SG-1000", self.window.ui.scanStatus.toPlainText())
        self.assertNotIn("未发现", self.window.ui.scanStatus.toPlainText())

        self.window.close()
        self.window = InstrumentConnectionWindow(self.service)
        self.assertEqual("SG-1000", self.window.ui.ModelSS.text())
        self.window.ui.CBSS.setChecked(True)
        self.window.disconnect_selected()
        wait_until(lambda: not self.window.is_busy)
        self.assertEqual("SG-1000", self.window.ui.ModelSS.text())
        self.window.ui.LESS.setText("192.168.1.11")
        self.assertEqual("未识别", self.window.ui.ModelSS.text())

    def test_query_classification_fills_unknown_model_and_allows_later_manual_connection(self):
        self.window.close()
        manager = ProbeManager({"SOUR1:VOLT?": "12", "SOUR1:CURR?": "1"})
        connector = PyVisaInstrumentConnector(resource_manager=manager,
                                              network_discoverer=lambda: NetworkDiscoveryResult())
        self.service = InstrumentConnectionService(connector, SupportedInstrumentDriverFactory())
        self.window = InstrumentConnectionWindow(self.service)
        self.window.scan_instruments()
        wait_until(lambda: not self.window.is_busy)
        self.assertEqual("192.168.1.10", self.window.ui.LEPS.text())
        self.assertEqual("UNKNOWN", self.window.ui.ModelPS.text())
        self.assertIn("通过功能查询识别为电源", self.window.ui.scanStatus.toPlainText())
        self.assertTrue(all(session.closed for session in manager.sessions))
        self.assertFalse(self.service.state("power_supply").connected)

        self.window.ui.CBPS.setChecked(True)
        self.window.connect_selected()
        wait_until(lambda: not self.window.is_busy)
        try:
            self.assertTrue(self.service.state("power_supply").connected)
            self.assertEqual("UNKNOWN", self.service.state("power_supply").model_name)
            self.assertEqual("UNKNOWN", self.window.ui.ModelPS.text())
            self.assertEqual(["*IDN?"], manager.sessions[-1].commands)
            self.assertFalse(manager.sessions[-1].closed)
        finally:
            self.service.disconnect("power_supply")

    def test_conflicting_query_result_is_explained_without_filling_ip(self):
        result = InstrumentScanResult((DiscoveredInstrument(
            "192.168.1.10", "OTHER,MULTI,1,1", classification_note="查询同时匹配信号源、电源，请手动选择类型",
        ),))
        with patch.object(self.service, "scan", return_value=result):
            self.window.scan_instruments()
            wait_until(lambda: not self.window.is_busy)
        self.assertEqual("", self.window.ui.LESS.text())
        self.assertEqual("", self.window.ui.LEPS.text())
        self.assertIn("同时匹配信号源、电源", self.window.ui.scanStatus.toPlainText())

    def test_multiple_candidates_require_choice_and_connected_ip_is_preserved(self):
        self.service.connect("signal_source", "192.168.1.99")
        result = InstrumentScanResult((
            DiscoveredInstrument("192.168.1.10", "Agilent,E8251A,1,1", "signal_source"),
            DiscoveredInstrument("192.168.1.20", "RIGOL,DP832,2,1", "power_supply"),
            DiscoveredInstrument("192.168.1.21", "UNI-T,UDP3305S-E,3,1", "power_supply"),
        ))
        with patch.object(self.service, "scan", return_value=result), patch(
            "autotesting.presentation.windows.instrument_connection_window.QInputDialog.getItem",
            return_value=("192.168.1.21 — UNI-T,UDP3305S-E,3,1", True),
        ) as choose:
            self.window.scan_instruments()
            wait_until(lambda: not self.window.is_busy)
        choose.assert_called_once()
        self.assertEqual("192.168.1.99", self.window.ui.LESS.text())
        self.assertEqual("192.168.1.21", self.window.ui.LEPS.text())
        self.assertEqual("UDP3305S-E", self.window.ui.ModelPS.text())

    def test_cancel_choice_keeps_existing_ip(self):
        self.window.ui.LEPS.setText("192.168.1.99")
        result = InstrumentScanResult(tuple(
            DiscoveredInstrument(f"192.168.1.{i}", "RIGOL,DP832,1,1", "power_supply") for i in (20, 21)
        ))
        with patch.object(self.service, "scan", return_value=result), patch(
            "autotesting.presentation.windows.instrument_connection_window.QInputDialog.getItem",
            return_value=("", False),
        ):
            self.window.scan_instruments()
            wait_until(lambda: not self.window.is_busy)
        self.assertEqual("192.168.1.99", self.window.ui.LEPS.text())

    def test_scan_runs_in_background_and_close_waits_for_completion(self):
        release = Event()
        def scan(known_addresses):
            release.wait(3)
            return InstrumentScanResult()
        self.window.ui.LESS.setText("169.254.232.233")
        self.window.show()
        try:
            with patch.object(self.service, "scan", side_effect=scan) as scan_call:
                self.window.ui.BTscan.click()
                self.assertTrue(self.window.is_busy)
                self.assertFalse(self.window.ui.BTscan.isEnabled())
                self.assertFalse(self.window.ui.BTconnect.isEnabled())
                self.assertFalse(self.window.ui.CBSS.isEnabled())
                self.assertTrue(self.window.ui.LESS.isReadOnly())
                self.window.scan_instruments()
                self.window.close()
                self.assertTrue(self.window.isVisible())
                release.set()
                wait_until(lambda: not self.window.is_busy)
                scan_call.assert_called_once_with(("169.254.232.233", "", ""))
                self.assertFalse(self.window.isVisible())
        finally:
            release.set()
            wait_until(lambda: not self.window.is_busy)

    def test_scan_error_restores_controls_and_explains_failure(self):
        with patch.object(self.service, "scan", side_effect=RuntimeError("VISA unavailable")):
            self.window.scan_instruments()
            wait_until(lambda: not self.window.is_busy)
        self.assertIn("VISA unavailable", self.window.ui.scanStatus.toPlainText())
        self.assertTrue(self.window.ui.BTscan.isEnabled())
        self.assertTrue(self.window.ui.BTconnect.isEnabled())
        self.assertFalse(self.window.ui.LESS.isReadOnly())

    def test_long_scan_errors_scroll_without_compressing_controls(self):
        self.window.setStyleSheet(STYLESHEET)
        self.window.show()
        with patch.object(self.service, "scan", return_value=InstrumentScanResult()):
            self.window.scan_instruments()
            wait_until(lambda: not self.window.is_busy)
        self.window.resize(self.window.minimumSize())
        self.qt_app.processEvents()

        ui = self.window.ui
        controls = (ui.LESS, ui.LESA, ui.LEPS, *self.window._status_labels.values(),
                    ui.BTscan, ui.BTconnect, ui.BTdisconnect, ui.BTclose)
        before = [widget.geometry() for widget in controls]
        error = ("169.254.232.233: VI_ERROR_RSRC_NFOUND (-1073807343): Insufficient location "
                 "information or the requested device or resource is not present in the system.")
        errors = InstrumentScanResult(errors=(error,) * 8 + ("最后一条错误",))
        with patch.object(self.service, "scan", return_value=errors):
            self.window.scan_instruments()
            wait_until(lambda: not self.window.is_busy)

        self.assertEqual(before, [widget.geometry() for widget in controls])
        for widget in controls:
            self.assertGreaterEqual(widget.height(), widget.minimumSizeHint().height())
            self.assertEqual(widget.height(), widget.visibleRegion().boundingRect().height())
        self.assertTrue(ui.scanStatus.isReadOnly())
        self.assertTrue(ui.scanStatus.toPlainText().endswith("最后一条错误"))
        scroll = ui.scanStatus.verticalScrollBar()
        self.assertGreater(scroll.maximum(), 0)
        self.assertEqual(0, scroll.value())


if __name__ == "__main__":
    unittest.main()
