"""应用装配入口，只负责创建依赖和启动 Qt。"""

import sys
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
        self.main_window.show()
        self.main_window.setWindowTitle(f"AutoTesting {__version__}")

    def run(self) -> int:
        return self.app.exec()


def main() -> int:
    return AutoTestingApplication().run()
