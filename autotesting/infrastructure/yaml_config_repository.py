"""YAML 项目配置仓储。"""

import os
import tempfile
from pathlib import Path
from typing import Any, Callable, Sequence, Tuple

import yaml

from autotesting.application.method_templates import migrate_noise_figure_item
from autotesting.domain.models import ConfigurationError, ProjectConfig


SAFE_DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


class YamlConfigRepository:
    """读取和原子写入 YAML 配置文件。"""

    _SUPPORTED_SUFFIXES = {".yaml", ".yml"}

    def load(self, path: Path) -> ProjectConfig:
        """读取第一个项目，保留单项目调用方的兼容行为。"""
        configs = self.load_all(path)
        if not configs:
            raise ConfigurationError("项目库中没有项目配置")
        return configs[0]

    def load_all(self, path: Path) -> Tuple[ProjectConfig, ...]:
        """读取同一 YAML 文件中由 ``---`` 分隔的全部项目配置。"""
        path = Path(path)
        self._validate_path(path)
        if not path.is_file():
            raise ConfigurationError(f"配置文件不存在: {path}")
        try:
            with path.open("r", encoding="utf-8") as handle:
                loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
                documents = [data for data in yaml.load_all(handle, Loader=loader) if data is not None]
        except (OSError, yaml.YAMLError) as exc:
            raise ConfigurationError(f"无法读取 YAML 配置: {exc}") from exc
        if not documents:
            raise ConfigurationError("YAML 中没有项目配置")
        if documents == [{"projects": []}]:
            return ()
        configs = []
        for index, data in enumerate(documents, start=1):
            if not isinstance(data, dict):
                raise ConfigurationError(f"YAML 第 {index} 个文档的顶层内容必须是对象")
            if "methods" in data and "project" not in data:
                raise ConfigurationError("这是方法库文件，请通过“管理自定义方法 → 导入方法”导入")
            config = ProjectConfig.from_mapping(data)
            config.test_items = [migrate_noise_figure_item(item) for item in config.test_items]
            configs.append(config)
        names = [config.project.name for config in configs]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ConfigurationError(f"同一 YAML 中项目名称不能重复: {', '.join(duplicates)}")
        return tuple(configs)

    def save(self, path: Path, config: ProjectConfig) -> None:
        self._save_documents(path, lambda handle: yaml.dump(
            config.to_mapping(),
            handle,
            Dumper=SAFE_DUMPER,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        ))

    def save_all(self, path: Path, configs: Sequence[ProjectConfig]) -> None:
        configs_to_save = tuple(configs)
        if not configs_to_save:
            self._save_documents(path, lambda handle: yaml.dump({"projects": []}, handle, Dumper=SAFE_DUMPER))
            return
        if len(configs_to_save) == 1:
            self.save(path, configs_to_save[0])
            return
        self._save_documents(path, lambda handle: yaml.dump_all(
            [config.to_mapping() for config in configs_to_save],
            handle,
            Dumper=SAFE_DUMPER,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            explicit_start=True,
        ))

    def _save_documents(self, path: Path, dump: Callable[[Any], None]) -> None:
        path = Path(path)
        self._validate_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        temporary_name = ""
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=str(path.parent),
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary_name = handle.name
                dump(handle)
            os.replace(temporary_name, path)
        except (OSError, yaml.YAMLError) as exc:
            if temporary_name:
                try:
                    Path(temporary_name).unlink(missing_ok=True)
                except OSError:
                    pass
            raise ConfigurationError(f"无法保存 YAML 配置: {exc}") from exc

    @classmethod
    def _validate_path(cls, path: Path) -> None:
        if path.suffix.lower() not in cls._SUPPORTED_SUFFIXES:
            raise ConfigurationError("配置文件扩展名必须是 .yaml 或 .yml")
