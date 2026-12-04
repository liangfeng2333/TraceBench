"""首次运行时创建独立的用户项目库，不覆盖用户已有配置。"""

from importlib.resources import files
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def initialize_default_projects(directory: Path) -> Path:
    destination = Path(directory) / "projects.yaml"
    if destination.exists():
        return destination
    resource = files("autotesting").joinpath("defaults").joinpath("projects.yaml")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, prefix=".projects.yaml.", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(resource.read_bytes())
        # 原子发布完整文件，多个实例同时启动时保留最先创建的项目库。
        try:
            if os.name == "nt":
                temporary.rename(destination)
            else:
                os.link(temporary, destination)
        except FileExistsError:
            pass
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination
