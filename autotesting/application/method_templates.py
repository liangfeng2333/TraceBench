"""开箱可用的六种测试方法；用户可复制编排后另存版本。"""

import hashlib
import json
from copy import deepcopy
from functools import lru_cache

from autotesting.application.workflow_modules import MODULES


DEFAULT_METHOD_VERSION = 1
METHOD_VERSIONS = {"testPowerWithConsumption": 4}
DEFAULT_METHODS = MODULES + (
    ("P1dB", "testP1dB"),
    ("扫频", "testSweep"),
    ("保存曲线", "testSaveSpectrum"),
    ("截图", "testScreenshot"),
    ("饱和功率与功耗", "testPowerWithConsumption"),
)


def workflow_digest(workflow):
    return hashlib.sha256(json.dumps(workflow, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def module_template(method):
    """返回独立的流程快照；六种算法本体保存在随包分发的 YAML 中。"""
    return deepcopy(_load_template(method))


@lru_cache(maxsize=16)
def _load_template(method):
    from importlib.resources import files
    import yaml
    if method not in {key for _, key in DEFAULT_METHODS}:
        raise ValueError(f"未知测试方法: {method}")
    resource = files("autotesting.application").joinpath("templates").joinpath(method + ".yaml")
    return yaml.safe_load(resource.read_text(encoding="utf-8"))


def builtin_methods():
    return [{"id": "builtin." + method, "name": name, "version": METHOD_VERSIONS.get(method, DEFAULT_METHOD_VERSION),
             "workflow": module_template(method), "builtin": True}
            for name, method in DEFAULT_METHODS]


def validate_method_reference(parameters):
    from autotesting.domain.models import ConfigurationError
    reference = parameters.get("WorkflowMethod")
    if reference is None:
        return
    if (not isinstance(reference, dict) or not isinstance(reference.get("id"), str)
            or not isinstance(reference.get("name"), str) or type(reference.get("version")) is not int or reference["version"] < 1
            or reference.get("sha256") != workflow_digest(parameters.get("Workflow"))):
        raise ConfigurationError("方法版本与流程内容不一致，请重新选择方法或另存新版本")
