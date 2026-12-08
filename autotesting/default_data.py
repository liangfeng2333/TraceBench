"""初始化本机项目库并合并发布包中的默认项目。"""

from dataclasses import replace
from hashlib import sha256
from importlib.resources import as_file, files
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable

import yaml
from PySide6.QtCore import QLockFile

from autotesting import APP_NAME, __version__
from autotesting.application.config_service import ConfigService
from autotesting.domain.models import ConfigurationError, ProjectConfig
from autotesting.infrastructure.app_settings_repository import AppSettingsRepository
from autotesting.infrastructure.yaml_config_repository import SAFE_DUMPER, YamlConfigRepository


def _bundled_projects_resource():
    return files("autotesting").joinpath("defaults").joinpath("projects.yaml")


def initialize_default_projects(directory: Path) -> Path:
    destination = Path(directory) / "projects.yaml"
    if not destination.exists():
        _create_project_library(destination, _bundled_projects_resource().read_bytes())
    return destination


def merge_bundled_projects(
    directory: Path, validator: Callable[[ProjectConfig], None],
) -> tuple[ProjectConfig, ...] | None:
    """处理尚未导入的随包项目，并返回已校验的项目库。"""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / "projects.yaml"
    lock = QLockFile(str(directory / "bundled_projects.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(5000):
        raise ConfigurationError("无法取得随包项目更新锁")
    try:
        return _merge_bundled_projects(destination, validator)
    finally:
        lock.unlock()


def _merge_bundled_projects(
    destination: Path, validator: Callable[[ProjectConfig], None],
) -> tuple[ProjectConfig, ...] | None:
    state_repository = AppSettingsRepository(destination.with_name("bundled_projects.json"))
    state = state_repository.load() if destination.exists() else {}
    bundle = _bundled_projects_resource()
    contents = bundle.read_bytes()
    bundle_digest = sha256(contents).hexdigest()
    if bundle_digest == state.get("bundle_sha256"):
        return None

    repository = YamlConfigRepository()
    service = ConfigService(repository)
    with as_file(bundle) as source:
        incoming = service.prepare_load(source, validator)
    if not incoming:
        raise ConfigurationError("发布包中没有项目配置")

    saved_digests = state.get("project_sha256")
    processed = (
        {digest for digest in saved_digests if isinstance(digest, str)}
        if isinstance(saved_digests, list) else set()
    )
    # 全新安装沿用随包文件的内容和排版。
    if not destination.exists() and _create_project_library(destination, contents):
        processed.update(_project_digest(config) for config in incoming)
        merged = incoming
    else:
        local = service.prepare_load(destination, validator)
        merged = _append_bundled_projects(local, incoming, processed)
        if len(merged) > len(local):
            repository.save_all(destination, merged)

    # 先写项目库。若记录写入失败，下次可按项目内容识别已加入的副本。
    state_repository.save({"bundle_sha256": bundle_digest, "project_sha256": sorted(processed)})
    return merged


def _project_digest(config: ProjectConfig) -> str:
    contents = yaml.dump(config.to_mapping(), Dumper=SAFE_DUMPER, allow_unicode=True, sort_keys=True)
    return sha256(contents.encode("utf-8")).hexdigest()


def _append_bundled_projects(
    local: tuple[ProjectConfig, ...], incoming: tuple[ProjectConfig, ...], processed: set[str],
) -> tuple[ProjectConfig, ...]:
    merged = list(local)
    local_names = {config.project.name for config in local}
    occupied_names = local_names | {config.project.name for config in incoming}
    for config in incoming:
        digest = _project_digest(config)
        if digest in processed:
            continue
        processed.add(digest)

        name = config.project.name
        release_prefix = f"{name}（随 {APP_NAME} "
        matching = [existing for existing in local if existing.project.name == name
                    or existing.project.name.startswith(release_prefix)]
        if any(replace(existing, project=replace(existing.project, name=name)) == config
               for existing in matching):
            continue
        if name in local_names:
            base_name = f"{release_prefix}{__version__} 发布）"
            name = base_name
            suffix = 2
            while name in occupied_names:
                name = f"{base_name} {suffix}"
                suffix += 1
            occupied_names.add(name)
            config = replace(config, project=replace(config.project, name=name))
        merged.append(config)
    return tuple(merged)


def _create_project_library(destination: Path, contents: bytes) -> bool:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, prefix=".projects.yaml.", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(contents)
        # 原子发布完整文件，多个实例同时启动时保留最先创建的项目库。
        try:
            if os.name == "nt":
                temporary.rename(destination)
            else:
                os.link(temporary, destination)
        except FileExistsError:
            return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True
