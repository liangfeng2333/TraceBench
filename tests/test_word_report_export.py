import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from autotesting.application.report_data import parse_report_input, report_result_columns, report_row_fields
from autotesting.domain.models import ProjectConfig, ProjectInfo, TestItem
from autotesting.domain.test_data import StoredTestCell, StoredTestRow
from autotesting.infrastructure.word_report_export import _fill_text_part


class WordReportKeywordsTest(unittest.TestCase):
    def test_random_range_samples_signed_decimals_exactly_and_validates_limits(self):
        self.assertEqual("  固定文字  ", parse_report_input("  固定文字  "))
        self.assertEqual("{型号}", parse_report_input("{型号}"))
        self.assertEqual("{型号,备注}", parse_report_input("{型号,备注}"))
        with patch("autotesting.application.report_data.randint", side_effect=(-125, 25, 4)) as draw:
            interval = parse_report_input(" { -1.25， .25 } ")
            self.assertEqual("-1.25", interval.sample())
            self.assertEqual("0.25", interval.sample())
            self.assertEqual("4", parse_report_input("{4,4}").sample())
        self.assertEqual([(-125, 25), (-125, 25), (4, 4)], [item.args for item in draw.call_args_list])
        with self.assertRaisesRegex(ValueError, "下限不能大于上限"):
            parse_report_input("{5,2.3}")

    def test_resolves_result_column_names_and_unique_item_name_without_id(self):
        config = ProjectConfig(ProjectInfo("Demo-LNB"), [
            TestItem("G8", {"name": "增益_1.65GHz"}),
            TestItem("D2", {"name": "高本振平坦度"}),
            TestItem("B4", {"name": "高本振平坦度"}),
        ])
        row = StoredTestRow("QA-001", (
            StoredTestCell("G8", "G8", "52.53", 52.53, "dB", "passed"),
            StoredTestCell("D2", "D2", "1.72", 1.72, "dB", "passed"),
        ))
        result_columns = report_result_columns(config, {
            "G8": "增益_1.65GHz", "D2": "高本振平坦度 [D2]", "P": "功率14.25GHz · 额定功耗",
        })
        source = """<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:r><w:t>{{增益_1.65GHz}} / {{高本振平坦度}} / {{高本振平坦度 [D2]}} / {{功率14.25GHz · 额定功耗}}</w:t></w:r>
        </w:p>""".encode("utf-8")
        result = ElementTree.fromstring(_fill_text_part(source, report_row_fields(row, result_columns)))
        self.assertEqual("52.53 / 1.72 / 1.72 / 未记录", result.find(".//{*}t").text)

    def test_only_marked_keywords_are_replaced_across_word_runs(self):
        source = """<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:p>
            <w:r><w:t>固定标题 {{序</w:t></w:r>
            <w:r><w:rPr><w:b/></w:rPr><w:t>列号}} / {{序列号}} / {{ 自定义 }} / 合格</w:t></w:r>
          </w:p>
          <w:p><w:r><w:t>{{序</w:t><w:tab/><w:t>列号}}</w:t></w:r></w:p>
          <w:p><w:r><w:t>{{序列号}} / {{测试日期}} / 测试日期</w:t></w:r></w:p>
        </w:hdr>""".encode("utf-8")
        result = _fill_text_part(source, {"序列号": "A & <B>", "测试日期": "2026-12-08"})
        word = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs = ElementTree.fromstring(result).findall("w:p", word)
        self.assertEqual(["固定标题 A & <B>", " / A & <B> / {{ 自定义 }} / 合格"],
                         [node.text for node in paragraphs[0].findall(".//w:t", word)])
        self.assertIsNotNone(paragraphs[0].find(".//w:rPr/w:b", word))
        self.assertEqual(["{{序", "列号}}"], [node.text for node in paragraphs[1].findall(".//w:t", word)])
        self.assertIsNotNone(paragraphs[1].find(".//w:tab", word))
        self.assertEqual("A & <B> / 2026-12-08 / 测试日期", paragraphs[2].find(".//w:t", word).text)
