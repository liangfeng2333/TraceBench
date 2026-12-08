"""配置及测试项增删改查用例。"""

from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Tuple

from autotesting.application.ports import ConfigRepository
from autotesting.domain.models import ConfigurationError, ProjectConfig, TestItem


@dataclass(frozen=True)
class ProjectImportPlan:
    destination: Path
    existing: Tuple[ProjectConfig, ...]
    incoming: Tuple[ProjectConfig, ...]
    conflicts: Tuple[str, ...]


@dataclass(frozen=True)
class ProjectImportResult:
    added: int
    replaced: int
    skipped: int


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
    ) -> Optional[ProjectConfig]:
        return self.apply_load(path, self.prepare_load(path, validator))

    def prepare_load(
        self, path: Path, validator: Optional[Callable[[ProjectConfig], None]] = None,
    ) -> Tuple[ProjectConfig, ...]:
        """读取和校验项目库，供后台准备配置。"""
        repository_load_all = getattr(self._repository, "load_all", None)
        if callable(repository_load_all):
            configs = tuple(repository_load_all(Path(path)))
        else:
            configs = (self._repository.load(Path(path)),)
        names = [config.project.name for config in configs]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ConfigurationError(f"同一配置文件中的项目名称不能重复: {', '.join(duplicates)}")
        if validator is not None:
            for config in configs:
                validator(config)
        return configs

    def apply_load(
        self, path: Path, configs: Tuple[ProjectConfig, ...], active_index: int = 0,
    ) -> Optional[ProjectConfig]:
        if configs and not 0 <= active_index < len(configs):
            raise ConfigurationError(f"配置序号超出范围: {active_index}")
        self._configs = list(configs)
        self._active_config_index = active_index if configs else -1
        self._path = Path(path)
        return self.config if configs else None

    def select_config(self, index: int) -> ProjectConfig:
        config_index = int(index)
        if not 0 <= config_index < len(self._configs):
            raise ConfigurationError(f"配置序号超出范围: {index}")
        self._active_config_index = config_index
        return self.config

    def prepare_import(
        self, source: Path, destination: Path,
        *, validator: Optional[Callable[[ProjectConfig], None]] = None,
    ) -> ProjectImportPlan:
        """读取并校验完整批次，供界面展示冲突；不修改文件或当前配置。"""
        incoming = ConfigService(self._repository)
        incoming.load(source, validator=validator)
        if not incoming.configs:
            raise ConfigurationError("导入文件中没有项目配置")
        existing = ConfigService(self._repository)
        if Path(destination).exists():
            existing.load(destination, validator=validator)
        local = {config.project.name: config for config in existing.configs}
        conflicts = tuple(config.project.name for config in incoming.configs
                          if config.project.name in local
                          and config.to_mapping() != local[config.project.name].to_mapping())
        return ProjectImportPlan(Path(destination), existing.configs, incoming.configs, conflicts)

    def apply_import(
        self, plan: ProjectImportPlan, *, conflict_policy: str = "error",
        before_commit: Optional[Callable[[ProjectConfig], None]] = None,
    ) -> ProjectImportResult:
        """按项目名合并到固定文件；原子写入成功后才提交内存状态。"""
        if conflict_policy not in {"error", "keep", "replace"}:
            raise ConfigurationError("无效的同名项目处理方式")
        if plan.conflicts and conflict_policy == "error":
            raise ConfigurationError(f"存在同名但内容不同的项目：{'、'.join(plan.conflicts)}，请选择保留本地或替换")
        merged = list(deepcopy(plan.existing))
        positions = {config.project.name: index for index, config in enumerate(merged)}
        added = replaced = skipped = 0
        for config in plan.incoming:
            name = config.project.name
            if name not in positions:
                positions[name] = len(merged)
                merged.append(deepcopy(config))
                added += 1
            elif name in plan.conflicts and conflict_policy == "replace":
                merged[positions[name]] = deepcopy(config)
                replaced += 1
            else:
                skipped += 1
        active_name = self.config.project.name if self._configs else plan.incoming[0].project.name
        active_index = positions.get(active_name, 0)
        if before_commit is not None:
            before_commit(merged[active_index])
        if added or replaced:
            repository_save_all = getattr(self._repository, "save_all", None)
            if callable(repository_save_all):
                repository_save_all(plan.destination, merged)
            elif len(merged) == 1:
                self._repository.save(plan.destination, merged[0])
            else:
                raise ConfigurationError("当前配置仓储不支持合并多个项目")
        self._configs = merged
        self._active_config_index = active_index
        self._path = plan.destination
        return ProjectImportResult(added, replaced, skipped)

    def select_project(self, project_name: str) -> ProjectConfig:
        normalized = str(project_name).strip()
        for index, config in enumerate(self._configs):
            if config.project.name == normalized:
                return self.select_config(index)
        raise ConfigurationError(f"配置文件中不存在项目: {project_name}")

    def delete_projects(self, project_names, *, before_commit=None) -> int:
        """先原子保存剩余项目，成功后提交内存；保留活动项目或切换到相邻项目。"""
        names = set(project_names)
        if not names:
            return 0
        unknown = names - set(self.project_names)
        if unknown:
            raise ConfigurationError(f"项目不存在: {'、'.join(sorted(unknown))}")
        active = self.config
        remaining = [config for config in self._configs if config.project.name not in names]
        index = (remaining.index(active) if active in remaining
                 else min(self._active_config_index, len(remaining) - 1))
        with self.transaction():
            self._configs = remaining
            self._active_config_index = index
            if before_commit is not None:
                before_commit(self.config if remaining else None)
            self.save()
        return len(names)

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
        self._store_configs(destination, self._configs)
        self._path = destination
        return destination

    def store_current_replacement(self, config: ProjectConfig) -> None:
        """Persist the candidate library before publishing its active project in memory."""
        if self._path is None:
            raise ConfigurationError("尚未加载配置文件")
        updated = list(self._configs)
        updated[self.active_config_index] = config
        self._store_configs(self._path, updated)

    def _store_configs(self, destination, configs):
        repository_save_all = getattr(self._repository, "save_all", None)
        if callable(repository_save_all):
            repository_save_all(destination, configs)
        elif len(configs) == 1:
            self._repository.save(destination, configs[0])
        else:
            raise ConfigurationError("当前配置仓储不支持保存多个项目")

    def export(
        self, path: Path, *, all_projects: bool = False,
        project_names: Optional[Iterable[str]] = None,
        validator: Optional[Callable[[ProjectConfig], None]] = None,
    ) -> int:
        """导出独立副本，保留当前来源路径、活动项目和所有方法快照。"""
        if not self._configs:
            raise ConfigurationError("尚未加载项目配置")
        destination = Path(path)
        if self._path is not None and (destination.resolve() == self._path.resolve() or (
                destination.exists() and self._path.exists() and destination.samefile(self._path))):
            raise ConfigurationError("导出文件不能覆盖当前项目源文件，请选择其他文件；修改源文件请使用编辑项目配置")
        if project_names is None:
            configs = self.configs if all_projects else (self.config,)
        else:
            names = set(project_names)
            if not names:
                raise ConfigurationError("请选择要导出的项目配置")
            unknown = names - set(self.project_names)
            if unknown:
                raise ConfigurationError(f"项目不存在: {'、'.join(sorted(unknown))}")
            configs = tuple(config for config in self._configs if config.project.name in names)
        if validator is not None:
            for config in configs:
                validator(config)
        repository_save_all = getattr(self._repository, "save_all", None)
        if callable(repository_save_all):
            repository_save_all(destination, configs)
        elif len(configs) == 1:
            self._repository.save(destination, configs[0])
        else:
            raise ConfigurationError("当前配置仓储不支持导出多个项目")
        return len(configs)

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
