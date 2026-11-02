"""独立的测试方法库，版本不可覆盖，项目携带固定版本的流程快照。"""

from copy import deepcopy
from pathlib import Path
from shutil import copy2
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
        users = self._read_users(self.path) if self.path.exists() else []
        result = builtin_methods() + deepcopy(users)
        for entry in result:
            entry["sha256"] = workflow_digest(entry["workflow"])
        return result

    @staticmethod
    def _read_users(path):
        """本机方法库与交换文件使用相同校验，整份通过后才允许合并。"""
        try:
            data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict) or "methods" not in data:
                raise ValueError("请选择方法库 YAML 文件（顶层必须包含 methods），项目配置请在主窗口导入")
            users = data["methods"]
            if not isinstance(users, list):
                raise ValueError("methods 必须是列表")
            seen = set()
            for entry in users:
                if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"].strip()
                        or entry["id"].startswith("builtin.") or entry.get("builtin")
                        or type(entry.get("version")) is not int or entry["version"] < 1
                        or not isinstance(entry.get("name"), str) or not entry["name"].strip()):
                    raise ValueError("方法记录格式错误")
                key = (entry["id"], entry["version"])
                if key in seen:
                    raise ValueError("方法版本重复")
                seen.add(key)
                validate_workflow(entry["workflow"])
                if entry.get("sha256") != workflow_digest(entry["workflow"]):
                    raise ValueError("方法内容校验失败")
            return users
        except (OSError, UnicodeError, yaml.YAMLError, KeyError, TypeError, ValueError, ConfigurationError) as exc:
            raise ConfigurationError(f"无法读取测试方法库 {path}: {exc}") from exc

    def import_file(self, path):
        """合并方法及其版本；相同版本跳过，内容冲突时整批拒绝。"""
        incoming = self._read_users(path)
        users = [entry for entry in self.entries() if not entry.get("builtin")]
        existing = {(entry["id"], entry["version"]): entry for entry in users}
        added, skipped = [], 0
        for entry in incoming:
            previous = existing.get((entry["id"], entry["version"]))
            if previous is not None:
                if previous["sha256"] != entry["sha256"] or previous["name"] != entry["name"]:
                    raise ConfigurationError(
                        f"方法“{entry['name']}” [{entry['id']}] 的 v{entry['version']} 与本地版本内容冲突，"
                        "本次导入未写入任何方法。请核对来源文件中的方法 ID、版本和内容。")
                skipped += 1
            else:
                added.append(entry)
        if added:
            self._save_users(users + sorted(added, key=lambda entry: (entry["id"], entry["version"])))
        return len(added), skipped

    def export_file(self, path, method_ids=None):
        """导出所选用户方法的全部版本；不改变本机方法库。"""
        destination = Path(path)
        if destination.resolve() == self.path.resolve() or (
                destination.exists() and self.path.exists() and destination.samefile(self.path)):
            raise ConfigurationError("导出文件不能覆盖当前方法库，请选择其他文件")
        users = [entry for entry in self.entries() if not entry.get("builtin")]
        if method_ids is not None:
            selected = set(method_ids)
            if not selected or selected - {entry["id"] for entry in users}:
                raise ConfigurationError("请选择有效的自定义方法")
            users = [entry for entry in users if entry["id"] in selected]
        if not users:
            raise ConfigurationError("没有可导出的自定义方法")
        YamlConfigRepository()._save_documents(destination, lambda handle: yaml.safe_dump(
            {"methods": users}, handle, allow_unicode=True, sort_keys=False))
        return len(users)

    def publish(self, workflow, method_id=None):
        validate_workflow(workflow)
        entries = self.entries()
        if method_id is not None and not any(entry["id"] == method_id for entry in entries):
            raise ConfigurationError("待更新的方法不存在")
        users = [entry for entry in entries if not entry.get("builtin")]
        digest = workflow_digest(workflow)
        # 发布是幂等操作，包括从没有方法引用的项目快照重新发布。
        identical = next((entry for entry in reversed(users) if entry["sha256"] == digest), None)
        if identical is not None:
            return deepcopy(identical)
        if method_id is None or method_id.startswith("builtin."):
            named = next((entry for entry in reversed(users) if entry["name"] == workflow["name"]), None)
            method_id = named["id"] if named else uuid4().hex
        version = max((entry["version"] for entry in entries if entry["id"] == method_id), default=0) + 1
        entry = {"id": method_id, "name": workflow["name"], "version": version,
                 "sha256": digest, "workflow": deepcopy(workflow)}
        users.append(entry)
        self._save_users(users)
        return deepcopy(entry)

    def delete(self, method_id):
        """删除用户方法的全部版本；项目内的固定快照不依赖此文件。"""
        if method_id.startswith("builtin."):
            raise ConfigurationError("内置方法不能删除")
        users = [entry for entry in self.entries() if not entry.get("builtin")]
        retained = [entry for entry in users if entry["id"] != method_id]
        if len(retained) == len(users):
            raise ConfigurationError("待删除的方法不存在")
        self._save_users(retained)

    def deduplicate(self):
        """备份后清除内容完全相同的历史记录，保留最后发布的 ID 和版本。"""
        users = [entry for entry in self.entries() if not entry.get("builtin")]
        seen, retained = set(), []
        for entry in reversed(users):
            if entry["sha256"] not in seen:
                seen.add(entry["sha256"])
                retained.append(entry)
        removed = len(users) - len(retained)
        if removed:
            backup = self.path.with_name(self.path.name + ".before-dedup.bak")
            try:
                # 不覆盖首次备份，以便恢复清理前的全部记录。
                if not backup.exists():
                    copy2(self.path, backup)
            except OSError as exc:
                raise ConfigurationError(f"无法备份测试方法库: {exc}") from exc
            self._save_users(list(reversed(retained)))
        return removed

    def _save_users(self, users):
        YamlConfigRepository()._save_documents(self.path, lambda handle: yaml.safe_dump({"methods": users}, handle,
            allow_unicode=True, sort_keys=False))

    @staticmethod
    def reference(entry):
        return {key: deepcopy(entry[key]) for key in ("id", "name", "version", "sha256")}


