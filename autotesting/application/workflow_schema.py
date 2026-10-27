"""流程动作表；校验、执行器和 Qt 属性编辑器共用。"""

from copy import deepcopy
from dataclasses import dataclass, replace
from autotesting.application.workflow_modules import MODULES
from autotesting.application.workflow_instruments import INSTRUMENT_STEPS, READINGS, WAITING


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str = "expression"
    default: object = "0"
    choices: tuple = ()
    unit: str = ""
    advanced: bool = False


@dataclass(frozen=True)
class Action:
    label: str
    fields: tuple = ()
    branches: tuple = ()
    category: str = "数据处理"
    description: str = ""
    keywords: tuple = ()
    hidden: bool = False


INSTRUMENTS = (("信号源", "signal_source"), ("频谱仪", "spectrum_analyzer"), ("电源", "power_supply"))
CHANNEL = Field("channel", "电源通道", "choice", 1, (("CH1", 1), ("CH2", 2), ("CH3", 3)))
TARGET = Field("target", "保存变量", "name", "value")
EXPRESSION = Field("expression", "表达式", "expression", "0")
UNIT = Field("unit", "结果单位", "text", "")
VARIABLE = Field("variable", "循环变量", "name", "index")
INSTRUMENT = Field("instrument", "仪器", "choice", "spectrum_analyzer", INSTRUMENTS)
COMMAND = Field("command", "SCPI 指令（变量写为 {freq}）", "text", "")
ACTIONS = {
    "guard": Action("执行并保证仪器清理", (), (("body", "执行步骤"), ("cleanup", "结束 / 异常清理"))),
    "validate_parameters": Action("校验测量参数", (Field("method", "参数规范", "choice", "testGainSteps", MODULES),
        Field("parameters", "待校验参数", "mapping", {}))),
    "require": Action("校验执行条件", (Field("condition", "必须满足的条件", default="True"),
        Field("message", "错误说明", "text", "流程执行条件不满足"))),
    "statistic_input": Action("按输入参数统计列表", (TARGET, Field("source", "列表表达式", default="values"),
        Field("parameter", "统计方式输入参数名", "text", "PowerStatistic"))),
    "read_parameter": Action("读取测量点参数", (Field("source", "参数组输入名称", "text", "GainPoints"),
        Field("index", "参数组索引", default="0"), Field("key", "参数名", "text", "SSFreq"),
        Field("default", "未覆盖时的值", default="SSFreq"), TARGET)),
    "collect": Action("收集依赖数据", (Field("kind", "数据类型", "choice", "measurements",
        (("测量值", "measurements"), ("功耗原始采样", "power"))),
        Field("parameters", "依赖及通道参数", "mapping", {}), UNIT, TARGET)),
    "channel_samples": Action("读取通道采样列表", (Field("channel", "通道", default="1"), TARGET)),
    "power_samples": Action("读取通道功耗采样", (Field("channel", "电源通道", default="1"), TARGET)),
    "sample": Action("记录测量点", (EXPRESSION, UNIT, Field("label", "测量点名称（可用 {变量名}）", "text", ""),
        Field("metadata", "测量信息", "mapping", {}), Field("judge", "启用判定", "bool", False),
        Field("parameters", "合格门限参数", "mapping", {}), Field("index", "逐点门限索引（-1 为整体）", default="-1"),
        Field("labels", "测量点名称参数组（留空不用）", "text", ""), Field("target", "保存限值裕量", "name", "margin"))),
    "result": Action("输出结构化结果", (EXPRESSION, UNIT,
        Field("judgment", "判定来源", "choice", "numeric", (("主数值", "numeric"), ("全部测量点", "all"), ("最后测量点", "last"))),
        Field("parameters", "主结果合格门限", "mapping", {}), Field("metadata", "结果信息", "mapping", {}),
        Field("columns", "结果列（测量信息键: 数值列表）", "mapping", {}))),
    "module": Action("执行测试模块", (Field("method", "测试模块", "choice", "testGainSteps", MODULES),
        Field("parameters", "模块参数（${参数名} 引用输入）", "mapping", {}), TARGET)),
    "module_output": Action("输出模块完整结果", (Field("source", "模块结果变量", "name", "value"),)),
    "dependency_value": Action("读取依赖项主结果", (Field("reference", "测试项 ID", "text", ""), TARGET)),
    "dependency_values": Action("读取依赖项测量列表", (Field("reference", "测试项 ID", "text", ""),
        Field("unit", "筛选单位（留空取全部）", "text", ""), TARGET)),
    "record": Action("记录结果列", (Field("key", "结果列 ID", "name", "result"), Field("label", "列名称", "text", ""),
        EXPRESSION, UNIT, Field("judge", "启用逐点判定", "bool", False),
        Field("minimum", "合格下限", default="0"), Field("maximum", "合格上限", default="1"))),
    "preset": Action("强制复位仪器", (Field("instrument", "仪器", "choice", "signal_source", INSTRUMENTS[:2]),)),
    "analyzer_rbw": Action("设置频谱仪 RBW", (Field("value", "RBW（Hz）", default="1000"), Field("auto", "自动", "bool", True))),
    "analyzer_vbw": Action("设置频谱仪 VBW", (Field("value", "VBW（Hz）", default="1000"), Field("auto", "自动", "bool", True))),
    "source_modulation": Action("信号源调制开关", (Field("enabled", "启用调制", "bool", False),)),
    "set": Action("设置变量 / 计算", (TARGET, EXPRESSION)),
    "append": Action("追加到数值列表", (Field("target", "列表变量", "name", "values"), EXPRESSION)),
    "statistic": Action("统计列表", (TARGET, Field("source", "列表表达式", default="values"),
        Field("mode", "统计方式", "choice", "average", (("最大值", "maximum"), ("最小值", "minimum"),
              ("平均值", "average"), ("极差", "range"), ("求和", "sum"))))),
    "wait": Action("等待", (Field("seconds", "等待秒数", default="0.2"),)),
    "serial": Action("发送串口指令", (Field("commands", "十六进制指令（每行一条）", "commands", ""),)),
    "source_frequency": Action("设置信号源频率", (Field("value", "频率（MHz）", default="1000"),)),
    "source_power": Action("设置信号源功率", (Field("value", "功率（dBm）", default="-40"),)),
    "source_output": Action("信号源输出开关", (Field("enabled", "开启 RF 输出", "bool", True),)),
    "analyzer_frequency": Action("设置频谱仪中心频率", (Field("value", "中心频率（MHz）", default="1000"),)),
    "analyzer_span": Action("设置频谱仪频宽", (Field("value", "频宽（MHz）", default="5"),)),
    "analyzer_reference": Action("设置频谱仪参考电平", (Field("value", "参考电平（dBm）", default="20"),)),
    "analyzer_peak": Action("采集频谱仪峰值功率", (TARGET,)),
    "power_voltage": Action("设置电源电压", (CHANNEL, Field("value", "电压（V）", default="0"))),
    "power_output": Action("电源输出开关", (CHANNEL, Field("enabled", "开启通道输出", "bool", True))),
    "power_measure": Action("采集电源数值", (CHANNEL,
        Field("measurement", "测量类型", "choice", "power", (("功耗（W）", "power"), ("电压（V）", "voltage"), ("电流（A）", "current"))), TARGET)),
    "scpi_write": Action("发送 SCPI 指令", (INSTRUMENT, COMMAND)),
    "scpi_query": Action("SCPI 查询数值", (INSTRUMENT, COMMAND, TARGET, UNIT)),
    "repeat": Action("循环：固定次数", (Field("count", "循环次数", default="1"), VARIABLE), (("body", "循环体"),)),
    "for_range": Action("循环：数值范围", (VARIABLE, Field("start", "起始值", default="1000"),
        Field("stop", "终止值（包含）", default="2000"), Field("step", "步进", default="100")), (("body", "循环体"),)),
    "for_each": Action("循环：遍历列表", (VARIABLE, Field("values", "数值列表表达式", default="[1, 2, 3]")), (("body", "循环体"),)),
    "for_table": Action("循环：测量点表格", (Field("source", "测量点表", "text", "GainPoints"),
        Field("variable", "当前行", "name", "point"), Field("fallback", "空表时执行默认测量点", "bool", True)), (("body", "每个测量点"),)),
    "group": Action("流程分组", (Field("label", "分组名称", "text", "仪器准备"),), (("body", "步骤"),)),
    "if": Action("条件判断", (Field("condition", "条件表达式", default="value > 0"),), (("then", "满足时"), ("else", "否则"))),
    "break": Action("退出当前循环"),
    "fail": Action("标记不合格", (Field("message", "不合格原因", "text", "流程条件不满足"),)),
    "stop": Action("结束流程", (Field("message", "结束原因", "text", "手动结束"),)),
    "output": Action("输出最终结果", (EXPRESSION, UNIT)),
}
LOOP_ACTIONS = {"repeat", "for_range", "for_each", "for_table"}
CATEGORIES = ("信号源", "频谱仪", "电源", "流程控制", "数据处理", "记录与判定", "通信与高级")

for key, (label, device, _method, definitions) in INSTRUMENT_STEPS.items():
    fields = [Field(name, title, kind, default, unit=unit) for name, title, kind, default, unit, _scale in definitions]
    if key in WAITING:
        seconds = {"source_preset": ".8", "analyzer_preset": ".8", "source_multitone": "2",
                   "analyzer_phase_noise": ".1", "analyzer_log_plot": ".2"}[key]
        fields.append(Field("seconds", "设置后等待", default=seconds, unit="s", advanced=True))
    if key == "analyzer_carrier":
        fields.append(Field("seconds", "载波搜索超时", default="18", unit="s"))
    if key in READINGS:
        fields.append(TARGET)
    if key == "analyzer_peak":
        fields.append(Field("frequency_target", "峰值频率结果", "name", "markerFrequency", advanced=True))
    category = "信号源" if device == "signal_source" else "频谱仪"
    ACTIONS[key] = Action(label, tuple(fields), category=category, description=f"{label}，按表单填写设置值或选择流程参数。",
        keywords=(key, "RF" if key == "source_output" else "", "PN" if "相噪" in label else ""))

# 技术性辅助节点不出现在添加列表中；新模板不使用这些节点。
for key in ("guard", "validate_parameters", "read_parameter", "module", "module_output", "output", "record", "preset", "statistic_input", "channel_samples"):
    ACTIONS[key] = replace(ACTIONS[key], hidden=True)
for key in ("repeat", "for_range", "for_each", "for_table", "if", "break", "wait", "group", "stop"):
    ACTIONS[key] = replace(ACTIONS[key], category="流程控制")
for key in ("sample", "result", "require", "fail"):
    ACTIONS[key] = replace(ACTIONS[key], category="记录与判定")
for key in ("serial", "scpi_write", "scpi_query"):
    ACTIONS[key] = replace(ACTIONS[key], category="通信与高级")
for key in ("power_voltage", "power_output", "power_measure"):
    ACTIONS[key] = replace(ACTIONS[key], category="电源")
ACTIONS["sample"] = replace(ACTIONS["sample"], label="记录测量点")
ACTIONS["sample"] = replace(ACTIONS["sample"], fields=ACTIONS["sample"].fields + (
    Field("display","结果显示","choice","detail",(("仅记录到测量明细","detail"),("显示为单独结果列","column"),("按测量点展开结果列","points"))),
    Field("column","结果列依据","text",""),Field("column_key","结果列编号","name","measurement",advanced=True)))
ACTIONS["result"] = replace(ACTIONS["result"], label="输出最终结果")
ACTIONS["power_measure"] = replace(ACTIONS["power_measure"], keywords=("功耗","电压","电流","采样","W"))
ACTIONS["collect"] = replace(ACTIONS["collect"], keywords=("功耗","采样","依赖","测试结果"))
ACTIONS["break"] = replace(ACTIONS["break"],keywords=("退出循环","停止扫描","break"))
ACTIONS["for_range"] = replace(ACTIONS["for_range"], fields=ACTIONS["for_range"].fields + (
    Field("include_stop", "补测终点", "bool", False),))
ACTIONS["analyzer_configure"] = Action("设置频谱参数", (
    Field("frequency","中心频率",default="29000",unit="MHz"), Field("span","频宽",default="5",unit="MHz"),
    Field("reference","参考电平",default="20",unit="dBm")), category="频谱仪",
    description="一次填写中心频率、频宽和参考电平。循环内可单独使用设置中心频率步骤。",keywords=("频谱","中心","频率","频宽"))
ACTIONS.pop("guard")


def search_actions(query="", category=None):
    words = query.casefold().split()
    return [(key, action) for key, action in ACTIONS.items() if not action.hidden
        and (not category or action.category == category)
        and all(word in " ".join((action.label, action.category, action.description, *action.keywords)).casefold() for word in words)]


def new_action(kind):
    spec = ACTIONS[kind]
    return {"action": kind, **{f.key: deepcopy(f.default) for f in spec.fields},
            **{key: [] for key, _label in spec.branches}}


def empty_workflow():
    return {"name": "自定义方法", "variables": {}, "steps": [], "max_steps": 10000, "timeout_seconds": 600,
        "schema_version":3,"cleanup":[new_action("source_modulation"),{**new_action("source_output"),"enabled":False},new_action("analyzer_spectrum")]}


def action_summary(node):
    if node["action"] == "group":
        return node["label"]
    values = []
    for field in ACTIONS[node["action"]].fields:
        value = node.get(field.key, field.default)
        if field.kind == "bool":
            value = "开启" if value else "关闭"
        elif field.kind == "choice":
            value = next((label for label, data in field.choices if data == value), value)
        elif field.kind == "mapping":
            value = f"{len(value)} 项" if isinstance(value, dict) else "待校验"
        if not field.advanced and field.key not in {"metadata", "columns", "index", "labels", "target"}:
            values.append(f"{field.label}: {str(value)[:55]}" + (f" {field.unit}" if field.unit else ""))
    return "；".join(values).replace("\n", " ")


def expression_kind(action, field):
    if action == "set" or action == "read_parameter" and field == "default":
        return None
    if action in {"if", "require"}:
        return "boolean"
    if action in {"for_each", "statistic", "statistic_input"}:
        return "list"
    return "number"
