"""测量点表的默认值、逐行数据及类型。"""

from autotesting.application.workflow_inputs import input_specs, validate_input_value
from autotesting.application.workflow_modules import resolve_parameters
from autotesting.domain.models import ConfigurationError


def table_spec(workflow, source):
    spec = next((spec for spec in input_specs(workflow) if spec["name"] == source and spec["type"] == "table"), None)
    if spec is None:
        raise ConfigurationError("请选择已声明的测量点表")
    return spec


def table_rows(workflow, inputs, source, fallback=False):
    spec = table_spec(workflow, source)
    rows = inputs[source]
    if not rows and fallback:
        rows = [{}]
    result = []
    for index, row in enumerate(rows):
        normalized = {}
        for column in spec["columns"]:
            key = column["name"]
            if key in row:
                value = row[key]
            elif "default" in column:
                value = resolve_parameters(column["default"], inputs)
            else:
                raise ConfigurationError(f"测量点表第 {index + 1} 行缺少 {column.get('label', key)}")
            normalized[key] = validate_input_value(column, value)
        if normalized.get("mode") in {"inside", "outside"} and normalized.get("minimum", 0) > normalized.get("maximum", 0):
            raise ConfigurationError(f"测量点表第 {index + 1} 行：下限不能大于上限")
        result.append(normalized)
    return result
