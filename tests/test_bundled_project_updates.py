"""验证打包版启动时本机项目库的增量更新。"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from autotesting import APP_NAME, __version__
from autotesting.default_data import merge_bundled_projects
from autotesting.domain.models import ConfigurationError, ProjectConfig, ProjectInfo
from autotesting.infrastructure.app_settings_repository import AppSettingsRepository
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository


class BundledProjectUpdatesTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bundle = Path(folder.name) / "bundled.yaml"
        self.directory = Path(folder.name) / "data"
        self.local = self.directory / "projects.yaml"
        self.state = self.directory / "bundled_projects.json"
        self.repository = YamlConfigRepository()
        self.validator = Mock()
        resource = patch("autotesting.default_data._bundled_projects_resource", return_value=self.bundle)
        resource.start()
        self.addCleanup(resource.stop)

    def test_appends_new_and_changed_projects_and_skips_identical_content(self):
        local = self.project("BUC", "我的参数")
        identical = self.project("LNB", "同一配置")
        generated_name = f"BUC（随 {APP_NAME} {__version__} 发布）"
        reserved = self.project(generated_name, "本机同名项目")
        self.repository.save_all(self.local, [local, identical, reserved])
        self.repository.save_all(
            self.bundle, [self.project("BUC", "新版参数"), identical, self.project("NEW", "新项目")],
        )

        prepared = merge_bundled_projects(self.directory, self.validator)
        merged = self.repository.load_all(self.local)
        self.assertEqual(merged, prepared)
        self.assertEqual((local, identical, reserved), merged[:3])
        self.assertEqual([generated_name + " 2", "NEW"], [config.project.name for config in merged[3:]])
        self.assertEqual("新版参数", merged[3].project.description)
        self.assertEqual(local.project.version, merged[3].project.version)

        original_bytes = self.local.read_bytes()
        self.validator.reset_mock()
        self.assertIsNone(merge_bundled_projects(self.directory, self.validator))
        self.validator.assert_not_called()
        self.assertEqual(original_bytes, self.local.read_bytes())

    def test_changed_bundle_skips_previously_processed_projects_after_local_edits(self):
        bundled = self.project("BUC", "默认值")
        self.repository.save_all(self.local, [self.project("BUC", "旧配置")])
        self.repository.save_all(self.bundle, [bundled])
        merge_bundled_projects(self.directory, self.validator)

        old, imported = self.repository.load_all(self.local)
        imported = replace(imported, project=replace(imported.project, description="本机修改后的版本"))
        self.repository.save_all(self.local, [old, imported])
        self.repository.save_all(self.bundle, [bundled, self.project("LNB", "新增")])
        merge_bundled_projects(self.directory, self.validator)
        self.assertEqual((old, imported, self.project("LNB", "新增")), self.repository.load_all(self.local))

    def test_new_install_matches_bundle_and_recreates_missing_library(self):
        self.repository.save_all(self.bundle, [self.project("BUC", "默认值")])
        for _ in range(2):
            merge_bundled_projects(self.directory, self.validator)
            self.assertEqual(self.bundle.read_bytes(), self.local.read_bytes())
            self.assertTrue(self.state.is_file())
            self.local.unlink()

    def test_invalid_bundle_preserves_library_and_makes_next_start_retry(self):
        self.repository.save_all(self.local, [self.project("BUC", "旧配置")])
        self.repository.save_all(self.bundle, [self.project("LNB", "新增")])
        original = self.local.read_bytes()
        self.validator.side_effect = ConfigurationError("校验失败")
        with self.assertRaisesRegex(ConfigurationError, "校验失败"):
            merge_bundled_projects(self.directory, self.validator)
        self.assertEqual(original, self.local.read_bytes())
        self.assertFalse(self.state.exists())

        self.validator.side_effect = None
        merge_bundled_projects(self.directory, self.validator)
        self.assertEqual(["BUC", "LNB"], [config.project.name for config in self.repository.load_all(self.local)])

    def test_retries_state_write_without_adding_a_second_copy(self):
        self.repository.save_all(self.local, [self.project("BUC", "旧配置")])
        self.repository.save_all(self.bundle, [self.project("BUC", "默认值")])
        with patch.object(AppSettingsRepository, "save", side_effect=OSError("写入失败")):
            with self.assertRaisesRegex(OSError, "写入失败"):
                merge_bundled_projects(self.directory, self.validator)
        self.assertFalse(self.state.exists())
        merged = self.local.read_bytes()

        merge_bundled_projects(self.directory, self.validator)
        self.assertEqual(merged, self.local.read_bytes())
        self.assertEqual(2, len(self.repository.load_all(self.local)))
        self.assertTrue(self.state.is_file())

    def test_concurrent_reconciliation_adds_each_project_once(self):
        self.repository.save_all(self.local, [self.project("BUC", "旧配置")])
        self.repository.save_all(self.bundle, [self.project("BUC", "默认值")])
        with ThreadPoolExecutor(2) as executor:
            first = executor.submit(merge_bundled_projects, self.directory, self.validator)
            second = executor.submit(merge_bundled_projects, self.directory, self.validator)
            results = (first.result(), second.result())
        merged = self.repository.load_all(self.local)
        self.assertCountEqual((None, merged), results)
        self.assertEqual(2, len(merged))

    @staticmethod
    def project(name, description):
        return ProjectConfig(ProjectInfo(name, "1.0.0", description))
