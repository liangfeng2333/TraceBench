import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from autotesting.bootstrap import AutoTestingApplication
from tests.qt_helpers import wait_until


class ExampleStartupTest(unittest.TestCase):
    def test_first_launch_loads_only_the_example(self):
        example = Path(__file__).parents[1] / "configs/examples/project.example.yaml"
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"AUTOTESTING_DATA_DIR": folder}):
            app = AutoTestingApplication(["startup-test"])
            window = app.main_window
            try:
                wait_until(lambda: not window.project_restore_pending, timeout=20)
                self.assertEqual(("ExampleProduct",), app.config_service.project_names)
                self.assertEqual(example.read_text(encoding="utf-8"),
                                 (Path(folder) / "projects.yaml").read_text(encoding="utf-8"))
                self.assertEqual({}, app.test_execution_service.validate_configuration())
            finally:
                window.close()
                wait_until(lambda: window._shutdown_complete)
