"""把结果表当前选区复制成独立、不可变的绘图数据。"""

import math
from collections import Counter

from PySide6.QtCore import Qt

from autotesting.application.result_curves import CurveValue, PNCurve, ResultCurves


RESULT_VALUE_ROLE = int(Qt.ItemDataRole.UserRole) + 1
RESULT_UNIT_ROLE = int(Qt.ItemDataRole.UserRole) + 2
RESULT_STATUS_ROLE = int(Qt.ItemDataRole.UserRole) + 3


def capture_result_curves(table):
    selected = {(index.row(), index.column()) for index in table.selectedIndexes()
                if not table.isColumnHidden(index.column()) and not table.isRowHidden(index.row())}
    if not selected:
        raise ValueError("请先选中要绘图的结果单元格；按 Ctrl 可多选不同 PN 的数据")
    header = table.horizontalHeader()
    columns = sorted({column for _, column in selected}, key=header.visualIndex)
    labels = [table.horizontalHeaderItem(column).text().replace("\n", " ")
              if table.horizontalHeaderItem(column) else f"测试项 {column + 1}" for column in columns]
    counts = Counter(labels)
    labels = [label if counts[label] == 1 else f"{label} [列 {column + 1}]" for label, column in zip(labels, columns)]
    curves, skipped = [], 0
    for row in sorted({row for row, _ in selected}, key=table.verticalHeader().visualIndex):
        values = []
        for column in columns:
            value = None
            if (row, column) in selected:
                cell = table.item(row, column)
                if cell is not None:
                    try:
                        text = cell.text().strip()
                        stored = cell.data(RESULT_VALUE_ROLE)
                        numeric = float(stored) if stored is not None and text == format(float(stored), ".6g") else float(text)
                        if math.isfinite(numeric):
                            unit = cell.data(RESULT_UNIT_ROLE)
                            if unit is None:
                                unit = next((line.split("：", 1)[1] for line in cell.toolTip().splitlines()
                                             if line.startswith("单位：")), "")
                            value = CurveValue(numeric, str(unit).strip())
                    except (ValueError, TypeError, OverflowError):
                        pass
                if value is None:
                    skipped += 1
            values.append(value)
        if any(value is not None for value in values):
            pn = table.verticalHeaderItem(row)
            curves.append(PNCurve(pn.text() if pn is not None else f"行 {row + 1}", tuple(values)))
    if not curves:
        raise ValueError("选中的单元格没有有效数值，请选择已完成的测试结果")
    return ResultCurves(tuple(labels), tuple(curves), skipped)
