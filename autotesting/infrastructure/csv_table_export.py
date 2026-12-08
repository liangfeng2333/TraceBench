"""将完整项目表格快照原子导出为 CSV。"""

import csv
import os
import tempfile
from pathlib import Path


def export_table_csv(path, columns):
    """导出 SN 和所有结果列，返回数据行数；保留单元格显示文本。"""
    destination = Path(path)
    if destination.suffix.lower() != ".csv":
        raise ValueError("导出文件的扩展名必须是 .csv")
    if not columns:
        raise ValueError("当前没有可导出的测试列")
    row_names = columns[0]["row_names"]
    temporary_name = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8-sig", newline="", dir=str(destination.parent),
            prefix=f".{destination.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temporary_name = handle.name
            writer = csv.writer(handle)
            writer.writerow(["SN", *(column["name"] for column in columns)])
            for row, pn in enumerate(row_names):
                writer.writerow([pn, *(column["values"][row] for column in columns)])
        os.replace(temporary_name, destination)
    finally:
        if temporary_name:
            try:
                Path(temporary_name).unlink(missing_ok=True)
            except OSError:
                pass
    return len(row_names)
