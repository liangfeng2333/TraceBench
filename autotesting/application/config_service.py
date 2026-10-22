"""配置及测试项增删改查用例。"""

from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple

from autotesting.application.ports import ConfigRepository
from autotesting.domain.models import ConfigurationError, ProjectConfig, TestItem


class ConfigService:
    """维护当前配置，并通过仓储完成加载和保存。"""

    def __init__(self, repository: ConfigRepository) -> None:
        self._repository = repository
        self._configs: List[ProjectConfig] = []
        self._active_config_index = -1
        self._path: Optional[Path] = None

    @property
    def current_path(self) -> Optional[Path]:
        return self._path

    @property
    def config(self) -> ProjectConfig:
        if self._active_config_index < 0:
            raise ConfigurationError("尚未加载项目配置")
        return self._configs[self._active_config_index]

    @property
    def configs(self) -> Tuple[ProjectConfig, ...]:
        return tuple(self._configs)

    @property
    def active_config_index(self) -> int:
        if self._active_config_index < 0:
            raise ConfigurationError("尚未加载项目配置")
        return self._active_config_index

    @property
    def project_names(self) -> Tuple[str, ...]:
        return tuple(config.project.name for config in self._configs)

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """导入/切换失败时恢复配置集合、活动项和来源路径。"""
        previous = (self._configs, self._active_config_index, self._path)
        try:
            yield
        except Exception:
            self._configs, self._active_config_index, self._path = previous
            raise

    def load(
        self, path: Path, validator: Optional[Callable[[ProjectConfig], None]] = None,
    ) -> ProjectConfig:
        repository_load_all = getattr(self._repository, "load_all", None)
        if callable(repository_load_all):
            configs = list(repository_load_all(Path(path)))
        else:
            configs = [self._repository.load(Path(path))]
        if not configs:
            raise ConfigurationError("配置文件中没有项目")
        names = [config.project.name for config in configs]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ConfigurationError(f"同一配置文件中的项目名称不能重复: {', '.join(duplicates)}")
        if validator is not None:
            for config in configs:
                validator(config)
        self._configs = configs
        self._active_config_index = 0
        self._path = Path(path)
        return self.config

    def select_config(self, index: int) -> ProjectConfig:
        config_index = int(index)
        if not 0 <= config_index < len(self._configs):
            raise ConfigurationError(f"配置序号超出范围: {index}")
        self._active_config_index = config_index
        return self.config

    def select_project(self, project_name: str) -> ProjectConfig:
        normalized = str(project_name).strip()
        for index, config in enumerate(self._configs):
            if config.project.name == normalized:
                return self.select_config(index)
        raise ConfigurationError(f"配置文件中不存在项目: {project_name}")

    def replace_current_config(self, config: ProjectConfig) -> None:
        """以新对象替换当前文档，便于 transaction 在保存失败时恢复。"""
        index = self.active_config_index
        updated = list(self._configs)
        updated[index] = config
        self._configs = updated

    def append_config(self, config: ProjectConfig) -> ProjectConfig:
        """在当前 YAML 文件末尾新增项目，并将它设为活动配置。"""
        if self._path is None:
            raise ConfigurationError("尚未加载配置文件")
        if config.project.name in self.project_names:
            raise ConfigurationError(f"项目名称已存在: {config.project.name}")
        added = deepcopy(config)
        self._configs = [*self._configs, added]
        self._active_config_index = len(self._configs) - 1
        return added

    def save(self, path: Optional[Path] = None) -> Path:
        destination = Path(path) if path is not None else self._path
        if destination is None:
            raise ConfigurationError("首次保存时必须指定配置文件路径")
        repository_save_all = getattr(self._repository, "save_all", None)
        if callable(repository_save_all):
            repository_save_all(destination, self._configs)
        else:
            if len(self._configs) != 1:
                raise ConfigurationError("当前配置仓储不支持保存多个项目")
            self._repository.save(destination, self.config)
        self._path = destination
        return destination

    def list_test_items(self) -> List[TestItem]:
        return [TestItem(item.item_id, deepcopy(item.parameters)) for item in self.config.test_items]

    def get_test_item(self, item_id: str) -> TestItem:
        return self.config.get_test_item(item_id)

    def create_test_item(
        self,
        item_id: str,
        parameters: Mapping[str, Any],
        position: Optional[int] = None,
    ) -> TestItem:
        item = TestItem(item_id, dict(deepcopy(parameters)))
        self.config.add_test_item(item, position)
        return self.config.get_test_item(item_id)

    def update_test_item(
        self,
        item_id: str,
        changes: Mapping[str, Any],
        new_item_id: Optional[str] = None,
    ) -> TestItem:
        existing = self.config.get_test_item(item_id)
        parameters: Dict[str, Any] = deepcopy(existing.parameters)
        parameters.update(deepcopy(dict(changes)))
        replacement = TestItem(new_item_id or item_id, parameters)
        self.config.update_test_item(item_id, replacement)
        return self.config.get_test_item(replacement.item_id)

    def delete_test_item(self, item_id: str) -> TestItem:
        return self.config.delete_test_item(item_id)
