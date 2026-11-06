"""应用装配入口，只负责创建依赖和启动 Qt。"""

import sys
import logging
from logging.handlers import RotatingFileHandler
from typing import Optional, Sequence

from PySide6.QtWidgets import QApplication

from autotesting.application.config_service import ConfigService
from autotesting.application.instrument_connection_service import InstrumentConnectionService
from autotesting.application.test_execution_service import TestExecutionService
from autotesting.application.test_selection_service import TestSelectionService
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
from autotesting.infrastructure.sqlite_test_data_repository import SqliteTestDataRepository
from autotesting.infrastructure.app_settings_repository import AppSettingsRepository
from autotesting.presentation.windows.main_window import MainWindow
from autotesting.presentation.theme import apply_theme
from autotesting.runtime_paths import data_directory
from autotesting.default_data import initialize_default_projects
from autotesting import __version__
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.pyvisa_connector import PyVisaInstrumentConnector


class AutoTestingApplication:
    """组装应用依赖并管理 Qt 应用生命周期。"""

    def __init__(self, argv: Optional[Sequence[str]] = None) -> None:
        qt_argv = list(argv) if argv is not None else sys.argv
        self.app = QApplication.instance() or QApplication(qt_argv)
        self.app.setApplicationName("AutoTesting")
        self.app.setApplicationVersion(__version__)
        # 主窗口完成清理并接受关闭后才退出，工具窗或装饰句柄变化不结束应用。
        self.app.setQuitOnLastWindowClosed(False)
        apply_theme(self.app)
        initialize_default_projects(data_directory())
        self.config_service = ConfigService(YamlConfigRepository())
        self.selection_service = TestSelectionService()
        self.instrument_connection_service = InstrumentConnectionService(
            PyVisaInstrumentConnector(),
            SupportedInstrumentDriverFactory(),
        )
        self.test_execution_service = TestExecutionService(
            self.config_service,
            self.instrument_connection_service,
        )
        self.test_data_repository = SqliteTestDataRepository(
            data_directory() / "test_results.sqlite3"
        )
        self.settings_repository = AppSettingsRepository(data_directory() / "app_settings.json")
        self.main_window = MainWindow(
            self.config_service,
            self.selection_service,
            self.instrument_connection_service,
            self.test_execution_service,
            self.test_data_repository,
            self.settings_repository,
        )
        self.main_window.closed.connect(self.app.quit)
        self.main_window.show()

    def run(self) -> int:
        logger = logging.getLogger(f"autotesting.runtime.{id(self)}")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        handler = RotatingFileHandler(data_directory() / "application.log", maxBytes=1024 * 1024,
                                      backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        on_last_window = lambda: logger.info("lastWindowClosed close_requested=%s", self.main_window._close_requested)
        on_quit = lambda: logger.info("aboutToQuit shutdown_complete=%s", self.main_window._shutdown_complete)
        self.app.lastWindowClosed.connect(on_last_window)
        self.app.aboutToQuit.connect(on_quit)
        try:
            logger.info("start version=%s platform=%s main_visible=%s", __version__, self.app.platformName(), self.main_window.isVisible())
            code = self.app.exec()
            logger.info("exit code=%s close_requested=%s shutdown_complete=%s", code,
                        self.main_window._close_requested, self.main_window._shutdown_complete)
            return code
        finally:
            self.app.lastWindowClosed.disconnect(on_last_window)
            self.app.aboutToQuit.disconnect(on_quit)
            logger.removeHandler(handler)
            handler.close()


def main() -> int:
    return AutoTestingApplication().run()
