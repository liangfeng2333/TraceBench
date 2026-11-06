"""首次运行时创建独立的用户项目库，不覆盖用户已有配置。"""

from importlib.resources import files
from pathlib import Path

from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository


def initialize_default_projects(directory: Path) -> Path:
    destination = Path(directory) / "projects.yaml"
    if destination.exists():
        return destination
    import yaml

    resource = files("autotesting").joinpath("defaults").joinpath("projects.yaml")
    documents = list(yaml.safe_load_all(resource.read_text(encoding="utf-8")))
    # 使用项目库同样的原子写入；默认配置不含设备地址、个人设置和测试记录。
    YamlConfigRepository()._save_documents(destination, lambda handle: yaml.safe_dump_all(
        documents, handle, allow_unicode=True, sort_keys=False))
    return destination
