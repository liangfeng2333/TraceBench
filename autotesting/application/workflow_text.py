"""公共运行字段、提示文本及受限文件名模板；不执行表达式或访问对象属性。"""

import re
from datetime import datetime
from itertools import islice
from string import Formatter

from autotesting.application.workflow_modules import walk_nodes
from autotesting.domain.models import ConfigurationError


RUNTIME_TEXT_DEFAULTS = {"timestamp": "20000101_000000_000000", "date": "20000101", "time": "000000",
                         "SN": "", "PN": "", "item_id": "", "item_name": ""}
INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def workflow_runtime_text_defaults(workflow, input_names):
    """老流程已定义 SN 时，继续使用它自己的变量和旧版序列号变量 PN。"""
    defaults = dict(RUNTIME_TEXT_DEFAULTS)
    if "SN" in input_names or "SN" in workflow.get("variables", {}):
        defaults.pop("SN")
        return defaults
    try:
        for node in islice(walk_nodes(workflow), 1000):
            if any(value == "SN" for key, value in node.items()
                   if key in {"target", "variable"} or key.endswith("_target")):
                defaults.pop("SN")
                break
    except (AttributeError, KeyError, TypeError, RecursionError):
        # 草稿可能尚未填写完整，正式校验会给出具体的步骤错误。
        pass
    return defaults


def message_parts(template):
    if not isinstance(template, str) or not template.strip() or len(template) > 4096:
        raise ConfigurationError("弹窗提示文本需为 1～4096 个字符")
    try:
        parts = list(Formatter().parse(template))
    except ValueError as exc:
        raise ConfigurationError(f"提示文本括号不匹配: {exc}") from exc
    for _literal, name, spec, conversion in parts:
        if name is None:
            continue
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name) or conversion:
            raise ConfigurationError("提示变量请使用 {变量名}，不支持属性、索引或类型转换")
        if spec and spec != "label" and not re.fullmatch(r"(?:0?[1-9]\d?)?(?:\.(?:[0-9]|1[0-2]))?[fFgGeEd]", spec):
            raise ConfigurationError("提示数值格式可用 .3f、04d 等，精度最多 12 位；选项名称使用 :label")
    return parts


def validate_message_template(template, known):
    for _literal, name, spec, _conversion in message_parts(template):
        if name is None:
            continue
        if name not in known:
            raise ConfigurationError(f"提示文本引用未定义变量: {name}")
        kind = known[name].kind
        if kind not in {"number", "boolean", "text", "unknown"}:
            raise ConfigurationError("提示文本只能引用单个数值、布尔值或文本，列表请先取单个值")
        if spec and spec != "label" and kind not in {"number", "unknown"}:
            raise ConfigurationError("提示文本的数值格式只能用于数值变量")


def render_message_template(template, variables, inputs=()):
    result = []
    for literal, name, spec, _conversion in message_parts(template):
        result.append(literal)
        if name is None:
            continue
        if name not in variables:
            raise ConfigurationError(f"提示文本引用未定义变量: {name}")
        value = variables[name]
        if not isinstance(value, (str, int, float, bool)):
            raise ConfigurationError("提示文本只能引用单个数值、布尔值或文本")
        if spec == "label":
            choices = next((entry.get("choices", []) for entry in inputs if entry["name"] == name), [])
            value = next((entry["label"] for entry in choices if entry["value"] == value), str(value))
            spec = ""
        try:
            result.append(format(value, spec))
        except (TypeError, ValueError) as exc:
            raise ConfigurationError(f"提示变量 {name} 的格式无效: {exc}") from exc
    message = "".join(result)
    if not message.strip() or len(message) > 16384:
        raise ConfigurationError("展开后的提示文本需为 1～16384 个字符")
    return message


def runtime_text_values(item=None, sn="", started=None):
    started = started or datetime.now()
    return {"timestamp": started.strftime("%Y%m%d_%H%M%S_%f"), "date": started.strftime("%Y%m%d"),
            "time": started.strftime("%H%M%S"), "SN": str(sn), "PN": str(sn),
            "item_id": item.item_id if item is not None else "",
            "item_name": item.name if item is not None else ""}


def filename_parts(template):
    if not isinstance(template, str) or not template.strip() or len(template) > 256:
        raise ConfigurationError("文件名前缀模板需为 1～256 个字符")
    try:
        parts = list(Formatter().parse(template))
    except ValueError as exc:
        raise ConfigurationError(f"文件名模板括号不匹配: {exc}") from exc
    for literal, name, spec, conversion in parts:
        if INVALID_FILENAME.search(literal):
            raise ConfigurationError("文件名固定文本不能包含路径分隔符或非法字符")
        if name is None:
            continue
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name) or conversion:
            raise ConfigurationError("文件名变量请使用 {变量名}，不支持属性、索引或类型转换")
        if spec and spec != "label" and not re.fullmatch(r"(?:0?[1-9]\d?)?(?:\.(?:[0-9]|1[0-2]))?[fFgGeEd]", spec):
            raise ConfigurationError("文件名数值格式可用 .3f、04d 等，精度最多 12 位；选项名称使用 :label")
    return parts


def validate_filename_template(template, known):
    parts = filename_parts(template)
    if all(name is None for _literal, name, _spec, _conversion in parts):
        render_filename_prefix(template, {})
    for _literal, name, spec, _conversion in parts:
        if name is not None:
            if name not in known:
                raise ConfigurationError(f"文件名引用未定义变量: {name}")
            kind = known[name].kind
            if kind not in {"number", "boolean", "text", "unknown"}:
                raise ConfigurationError("文件名只能引用单个数值、布尔值或文本，列表请先取单个值")
            if spec and spec != "label" and kind not in {"number", "unknown"}:
                raise ConfigurationError("文件名的数值格式只能用于数值变量")


def render_filename_prefix(template, variables, inputs=()):
    result = []
    for literal, name, spec, _conversion in filename_parts(template):
        result.append(literal)
        if name is None:
            continue
        if name not in variables:
            raise ConfigurationError(f"文件名引用未定义变量: {name}")
        value = variables[name]
        if isinstance(value, (list, dict)):
            raise ConfigurationError("文件名只能引用单个数值、布尔值或文本")
        if spec == "label":
            choices = next((entry.get("choices", []) for entry in inputs if entry["name"] == name), [])
            text = next((entry["label"] for entry in choices if entry["value"] == value), str(value))
        else:
            try:
                text = format(value, spec)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(f"文件名变量 {name} 的格式无效: {exc}") from exc
        result.append(INVALID_FILENAME.sub("_", text))
    prefix = "".join(result)
    if not prefix.strip() or len(prefix) > 80 or prefix.endswith((".", " ")):
        raise ConfigurationError("展开后的文件名前缀需为 1～80 个字符，末尾不能为点或空格")
    return prefix
