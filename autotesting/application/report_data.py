"""整理 Word 报告的结果列、SN 和手填字段。"""

from dataclasses import dataclass
from random import randint
import re
from typing import Mapping

from autotesting.domain.models import ProjectConfig
from autotesting.domain.test_data import StoredTestRow
from autotesting.domain.test_results import TestStatus


SN_KEYWORDS = ("SN", "S/N", "序列号")
NOT_RECORDED = "未记录"
_DECIMAL_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
_RANDOM_RANGE = re.compile(rf"\{{\s*({_DECIMAL_NUMBER})\s*[,，]\s*({_DECIMAL_NUMBER})\s*\}}")


@dataclass(frozen=True)
class ReportRandomRange:
    lower: int
    upper: int
    decimal_places: int

    def sample(self) -> str:
        value = randint(self.lower, self.upper)
        if not self.decimal_places:
            return str(value)
        digits = str(abs(value)).zfill(self.decimal_places + 1)
        whole, fraction = digits[:-self.decimal_places], digits[-self.decimal_places:]
        sign = "-" if value < 0 else ""
        return f"{sign}{whole}.{fraction}"


def parse_report_input(value: str) -> str | ReportRandomRange:
    match = _RANDOM_RANGE.fullmatch(value.strip())
    if match is None:
        return value

    limits = match.groups()
    decimal_places = max(len(limit.partition(".")[2]) for limit in limits)
    # 按最细的小数位把区间转换为整数，避免浮点舍入改变端点。
    scaled = []
    for limit in limits:
        whole, _, fraction = limit.lstrip("+-").partition(".")
        magnitude = int(whole + fraction.ljust(decimal_places, "0"))
        scaled.append(-magnitude if limit.startswith("-") else magnitude)
    lower, upper = scaled
    if lower > upper:
        raise ValueError("随机数范围的下限不能大于上限。")
    return ReportRandomRange(lower, upper, decimal_places)


def report_result_columns(config: ProjectConfig, column_names: Mapping[str, str]) -> dict[str, str | None]:
    """用表头匹配列，唯一的测试项名称也可以省略表头的 [ID] 后缀。"""
    items = {item.item_id: item for item in config.test_items}
    names = {}
    aliases = {}
    for key, name in column_names.items():
        names.setdefault(name.strip(), []).append(key)
        item = items.get(key)
        if item is not None and name == f"{item.name} [{key}]":
            aliases.setdefault(item.name.strip(), []).append(key)
    return {name: keys[0] if len(keys) == 1 else None for name, keys in {**aliases, **names}.items()}


def report_row_fields(
    row: StoredTestRow, result_columns: Mapping[str, str | None],
    manual_fields: Mapping[str, str | ReportRandomRange] | None = None,
) -> dict[str, str]:
    readings = {
        cell.column_key: ("测试错误" if cell.status == TestStatus.ERROR.value
                          else cell.display_text.strip() or NOT_RECORDED)
        for cell in row.cells
    }
    manual = {name: value if isinstance(value, str) else value.sample()
              for name, value in (manual_fields or {}).items()}
    return {**manual, **{name: readings.get(key, NOT_RECORDED) for name, key in result_columns.items()},
            **dict.fromkeys(SN_KEYWORDS, row.pn)}
