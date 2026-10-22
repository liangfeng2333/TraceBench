"""独立的测试方法库，版本不可覆盖，项目携带固定版本的流程快照。"""

from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import yaml

from autotesting.application.method_templates import builtin_methods, workflow_digest
from autotesting.application.workflow_test_step import validate_workflow
from autotesting.domain.models import ConfigurationError
from autotesting.infrastructure.yaml_config_repository import YamlConfigRepository
from autotesting.runtime_paths import data_directory


class TestMethodLibrary:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else data_directory() / "test_methods_v3.yaml"

    def entries(self):
        users = []
        if self.path.exists():
            try:
                data = yaml.safe_load(self.path.read_text(encoding="utf-8"))
                users = data["methods"]
                if not isinstance(users, list):
                    raise ValueError("methods 必须是列表")
                seen = set()
                for entry in users:
                    if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str)
                            or entry["id"].startswith("builtin.") or type(entry.get("version")) is not int or entry["version"] < 1
                            or not isinstance(entry.get("name"), str) or not entry["name"].strip()):
                        raise ValueError("方法记录格式错误")
                    key = (entry["id"], entry["version"])
                    if key in seen:
                        raise ValueError("方法版本重复")
                    seen.add(key)
                    validate_workflow(entry["workflow"])
                    if entry.get("sha256") != workflow_digest(entry["workflow"]):
                        raise ValueError("方法内容校验失败")
            except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
                raise ConfigurationError(f"无法读取测试方法库: {exc}") from exc
        result = builtin_methods() + deepcopy(users)
        for entry in result:
            entry["sha256"] = workflow_digest(entry["workflow"])
        return result

    def publish(self, workflow, method_id=None):
        validate_workflow(workflow)
        entries = self.entries()
        if method_id is not None and not any(entry["id"] == method_id for entry in entries):
            raise ConfigurationError("待更新的方法不存在")
        if method_id is None or method_id.startswith("builtin."):
            method_id = uuid4().hex
        version = max((entry["version"] for entry in entries if entry["id"] == method_id), default=0) + 1
        entry = {"id": method_id, "name": workflow["name"], "version": version,
                 "sha256": workflow_digest(workflow), "workflow": deepcopy(workflow)}
        users = [entry for entry in entries if not entry.get("builtin")]
        users.append(entry)
        YamlConfigRepository()._save_documents(self.path, lambda handle: yaml.safe_dump({"methods": users}, handle,
            allow_unicode=True, sort_keys=False))
        return deepcopy(entry)

    @staticmethod
    def reference(entry):
        return {key: deepcopy(entry[key]) for key in ("id", "name", "version", "sha256")}


