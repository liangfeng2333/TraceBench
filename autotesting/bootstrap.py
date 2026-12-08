"""应用装配入口，只负责创建依赖和启动 Qt。"""

from functools import partial
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from threading import Timer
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
from autotesting.default_data import initialize_default_projects, merge_bundled_projects
from autotesting import APP_NAME, __version__
from drivers.instrument_factory import SupportedInstrumentDriverFactory
from drivers.pyvisa_connector import PyVisaInstrumentConnector


class AutoTestingApplication:
    """组装应用依赖并管理 Qt 应用生命周期。"""

    def __init__(self, argv: Optional[Sequence[str]] = None) -> None:
        qt_argv = list(argv) if argv is not None else sys.argv
        self.app = QApplication.instance() or QApplication(qt_argv)
        self.app.setApplicationName(APP_NAME)
        self.app.setApplicationDisplayName(APP_NAME)
        self.app.setApplicationVersion(__version__)
        # 窗口关闭后保留事件循环，让后台清理可以完成。
        self.app.setQuitOnLastWindowClosed(False)
        apply_theme(self.app)
        directory = data_directory()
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
        self.test_data_repository = SqliteTestDataRepository(directory / "test_results.sqlite3")
        self.settings_repository = AppSettingsRepository(directory / "app_settings.json")
        update_projects = partial(merge_bundled_projects, directory) if getattr(sys, "frozen", False) else None
        self.main_window = MainWindow(
            self.config_service,
            self.selection_service,
            self.instrument_connection_service,
            self.test_execution_service,
            self.test_data_repository,
            self.settings_repository,
            project_config_path=directory / "projects.yaml",
            initialize_projects=partial(initialize_default_projects, directory),
            update_projects=update_projects,
        )
        self.app.setWindowIcon(self.main_window.windowIcon())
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
        on_closing = lambda: logger.info("close requested")
        on_quit = lambda: logger.info("aboutToQuit shutdown_complete=%s", self.main_window._shutdown_complete)
        self.app.lastWindowClosed.connect(on_last_window)
        self.main_window.closing.connect(on_closing)
        self.app.aboutToQuit.connect(on_quit)
        try:
            logger.info("start version=%s platform=%s main_visible=%s", __version__, self.app.platformName(), self.main_window.isVisible())
            code = self.app.exec()
            logger.info("exit code=%s close_requested=%s shutdown_complete=%s", code,
                        self.main_window._close_requested, self.main_window._shutdown_complete)
            return code
        finally:
            self.app.lastWindowClosed.disconnect(on_last_window)
            self.main_window.closing.disconnect(on_closing)
            self.app.aboutToQuit.disconnect(on_quit)
            logger.removeHandler(handler)
            handler.close()


def _start_exit_deadline() -> None:
    # 即使驱动卡在底层 I/O 或 Qt 正在析构，也能结束独立应用进程。
    watchdog = Timer(3.0, os._exit, args=(1,))
    watchdog.daemon = True
    watchdog.start()


def main() -> int:
    application = AutoTestingApplication()
    application.main_window.closing.connect(_start_exit_deadline)
    return application.run()
