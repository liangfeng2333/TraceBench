"""开发运行与安装运行的数据目录选择。"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autotesting.runtime_paths import data_directory


class RuntimePathsTest(unittest.TestCase):
    def test_environment_override_uses_explicit_data_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"AUTOTESTING_DATA_DIR": directory}):
                self.assertEqual(Path(directory).resolve(), data_directory())

    def test_source_checkout_keeps_existing_logs_directory(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(Path(__file__).parents[1] / "logs", data_directory())
