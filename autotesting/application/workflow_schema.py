"""流程动作表；校验、执行器和 Qt 属性编辑器共用。"""

from copy import deepcopy
from dataclasses import dataclass, replace
from autotesting.application.workflow_modules import MODULES
from autotesting.application.workflow_instruments import INSTRUMENT_STEPS, READINGS, WAITING
from autotesting.application.workflow_noise_figure import NOISE_FIGURE_ACTION
from autotesting.domain.models import POWER_CONTROL_CHANNELS, POWER_MODES, POWER_SAMPLE_CHANNELS, normalize_power_mode


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str = "expression"
    default: object = "0"
    choices: tuple = ()
    unit: str = ""
    advanced: bool = False
    optional: bool = False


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
CHANNEL = Field("channel", "电源通道", "choice", 1, tuple((label, channel) for channel, label in POWER_CONTROL_CHANNELS.items()))
SAMPLE_CHANNEL = replace(CHANNEL, choices=tuple((label, channel) for channel, label in POWER_SAMPLE_CHANNELS.items()))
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
        Field("judgment", "判定来源", "choice", "numeric", (("主数值", "numeric"), ("主数值与结果列", "numeric_and_columns"), ("全部测量点", "all"), ("最后测量点", "last"))),
        Field("parameters", "主结果合格门限", "mapping", {}), Field("metadata", "结果信息", "mapping", {}),
        Field("columns", "结果列（测量信息键: 数值列表）", "mapping", {}),
        Field("show_primary", "同时显示主结果列", "bool", False, optional=True))),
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
    "prompt": Action("弹窗提示", (
        Field("dialog_title", "弹窗标题", "text", "操作提示"),
        Field("message", "提示内容", "text", "请确认操作已完成，然后继续测试。"),
    ), category="流程控制", description="显示多行提示，点击继续后执行后续步骤。标题和内容可插入流程参数、步骤结果及当前 SN 等变量。",
        keywords=("弹窗", "提示", "消息", "确认", "变量", "人工操作")),
    "serial": Action("发送串口指令", (Field("commands", "十六进制指令（每行一条）", "commands", ""),)),
    "serial_frame": Action("发送 HEX 帧（变量 + CRC）", (
        Field("frame", "帧模板", "serial_frame", {"template": "", "fields": {}}),
    ), description="用固定 HEX 字节和自定义字段组帧。字段可绑定流程数值、自动计算长度或生成 CRC。",
        keywords=("串口", "报文", "帧长", "校验")),
    "source_frequency": Action("设置信号源频率", (Field("value", "频率（MHz）", default="1000"),)),
    "source_power": Action("设置信号源功率", (Field("value", "功率（dBm）", default="-40"),)),
    "source_output": Action("信号源输出开关", (Field("enabled", "开启 RF 输出", "bool", True),)),
    "analyzer_frequency": Action("设置频谱仪中心频率", (Field("value", "中心频率（MHz）", default="1000"),)),
    "analyzer_span": Action("设置频谱仪频宽", (Field("value", "频宽（MHz）", default="5"),)),
    "analyzer_reference": Action("设置频谱仪参考电平", (Field("value", "参考电平（dBm）", default="20"),)),
    "analyzer_peak": Action("采集频谱仪峰值功率", (TARGET,)),
    NOISE_FIGURE_ACTION: Action("采集噪声系数", (
        Field("rf_frequencies", "输入 RF 频点列表", default="[10700]", unit="MHz"),
        Field("lo_frequency", "本振频率（同频填 0）", default="0", unit="MHz"),
        Field("averages", "平均次数", default="10"),
        Field("frequency_target", "保存输入 RF（Hz）", "name", "nfRfFrequencies"),
        Field("if_frequency_target", "保存输出 IF（Hz）", "name", "nfIfFrequencies"),
        Field("target", "保存噪声系数（dB）", "name", "nfValues"),
        Field("gain_target", "保存增益（dB）", "name", "nfGains"),
        Field("parameters", "测量点合格规则（可选）", "mapping", {}, optional=True),
    ), category="频谱仪", description="按已校准的频点批量采集 NF 和增益并记录逐点明细。频点、本振和平均次数可使用固定值或流程输入。",
        keywords=("NF", "噪声系数", "LNB", "增益", "校准")),
    "power_voltage": Action("设置电源电压", (CHANNEL, Field("value", "电压（V）", default="0"))),
    "power_current": Action("设置电源限流", (CHANNEL, Field("value", "限流（A）", default="0"))),
    "power_mode": Action("设置电源模式", (Field("mode", "电源模式", "choice", "independent",
                                                tuple((label, mode) for mode, label in POWER_MODES.items() if mode)),)),
    "power_output": Action("电源输出开关", (CHANNEL, Field("enabled", "开启通道输出", "bool", True))),
    "power_measure": Action("采集电源数值", (SAMPLE_CHANNEL,
        Field("measurement", "测量类型", "choice", "power", (("功耗（W）", "power"), ("电压（V）", "voltage"), ("电流（A）", "current"))), TARGET)),
    "power_sample": Action("记录功耗采样", (
        Field("point", "采样点名称", "text", "带载功耗"),
        Field("channels", "采样通道", "channels", [1]),
        Field("count", "采样次数", default="1"),
        Field("interval", "采样间隔", default="0.1", unit="s"),
        Field("skip_disabled", "跳过关闭的通道", "bool", False),
        Field("totals_target", "保存有效总功耗列表（选填）", "text", "", advanced=True, optional=True),
    ), category="电源", description="在此位置采集一轮或多轮功耗，可将有效轮次的总功耗交给后续步骤。"),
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
        fields.append(Field("fresh_sweep", "单次扫频后读取（随后恢复连续扫描）", "bool", False,
                            advanced=True, optional=True))
        fields.append(Field("retry_window", "复测电平窗口（留空不复测）", default="[]", unit="dBm",
                            advanced=True, optional=True))
    category = "信号源" if device == "signal_source" else "频谱仪"
    ACTIONS[key] = Action(label, tuple(fields), category=category, description=f"{label}，按表单填写设置值或选择流程参数。",
        keywords=(key, "RF" if key == "source_output" else "", "PN" if "相噪" in label else ""))

ACTIONS["analyzer_scale"] = replace(ACTIONS["analyzer_scale"],
    description="设置频谱仪对数纵轴每格电平，单位 dB/div，默认 10，范围 0.1～20。参考电平保持原设置。",
    keywords=("Scale", "刻度", "每格", "纵轴", "dB/div", "平坦度"))

# 技术性辅助节点不出现在添加列表中；新模板不使用这些节点。
for key in ("guard", "validate_parameters", "read_parameter", "module", "module_output", "output", "record", "preset", "statistic_input", "channel_samples"):
    ACTIONS[key] = replace(ACTIONS[key], hidden=True)
for key in ("repeat", "for_range", "for_each", "for_table", "if", "break", "wait", "group", "stop"):
    ACTIONS[key] = replace(ACTIONS[key], category="流程控制")
for key in ("sample", "result", "require", "fail"):
    ACTIONS[key] = replace(ACTIONS[key], category="记录与判定")
for key in ("serial", "serial_frame", "scpi_write", "scpi_query"):
    ACTIONS[key] = replace(ACTIONS[key], category="通信与高级")
for key in ("power_voltage", "power_current", "power_mode", "power_output", "power_measure"):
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

# 频谱采集步骤返回独立的频率和电平列表，供后续统计、记录及导出使用。
TRACE_NUMBER = Field("trace", "迹线编号", default="1")
REFRESH_WAIT = Field("seconds", "采集前等待刷新", default="0.2 + measurementDelay", unit="s")
FREQUENCY_RESULT = Field("frequency_target", "保存频率（Hz）", "name", "frequencies")
FREQUENCY_POINT_MODES = (("最大", "maximum"), ("最小", "minimum"), ("偏移", "offset"), ("指定频率", "fixed"))


def spectrum_field_active(action, field, mode):
    return (action, field) != ("analyzer_frequency_point", "frequency") or mode not in ("maximum", "minimum")


SPECTRUM_ACTIONS = {
    "analyzer_trace_display": Action("迹线显示 / 隐藏", (TRACE_NUMBER,
        Field("enabled", "显示迹线", "bool", True)),
        description="控制指定 Trace 的显示；隐藏时保留原来的更新状态。"),
    "analyzer_trace_update": Action("迹线更新开关", (TRACE_NUMBER,
        Field("enabled", "更新迹线", "bool", True)),
        description="关闭更新以冻结指定 Trace，其他迹线继续扫描；显示状态保持原设置。"),
    "analyzer_trace_restart": Action("迹线重新累积", (TRACE_NUMBER,),
        description="按当前迹线模式重新开始采集，保留显示和更新开关。冻结时需重新开启更新才能继续累积；仪器共用的平均/保持计数可能同时重启。"),
    "analyzer_trace_copy": Action("复制迹线", (
        Field("source_trace", "源迹线编号", default="1"),
        Field("destination_trace", "目标迹线编号", default="2")),
        description="将源迹线复制到另一条 Trace，目标设为显示且停止更新，作为参考线。源迹线状态不变。"),
    "analyzer_frequency_range": Action("设置扫描起止频率", (
        Field("start", "起始频率", default="1000", unit="MHz"),
        Field("stop", "终止频率", default="2000", unit="MHz"))),
    "analyzer_input": Action("设置输入衰减和前置放大器", (
        Field("auto", "自动输入衰减", "bool", True),
        Field("attenuation", "手动输入衰减", default="10", unit="dB"),
        Field("preamp", "前置放大器", "bool", False))),
    "analyzer_detector": Action("设置检波方式", (TRACE_NUMBER,
        Field("detector", "检波方式", "choice", "POS", (
            ("自动", "AUTO"), ("正峰值", "POS"), ("负峰值", "NEG"),
            ("采样", "SAMP"), ("平均", "AVER"), ("正常", "NORM"))))),
    "analyzer_trace_mode": Action("设置迹线模式", (TRACE_NUMBER,
        Field("mode", "迹线模式", "choice", "WRIT", (
            ("实时 / 清除写入", "WRIT"), ("最大保持", "MAXH"), ("最小保持", "MINH"), ("平均", "AVER"))),
        Field("count", "平均 / 保持次数", default="10"),
        Field("clear", "重新开始累积", "bool", True)),
        description="连续扫描下保持会持续累积；平均次数控制平滑程度。重新开始累积会同时重启平均和保持计数。"),
    "analyzer_sweep": Action("设置扫描时间和点数", (
        Field("auto", "自动扫描时间", "bool", True),
        Field("seconds", "手动扫描时间", default="0.1", unit="s"),
        Field("points", "扫描点数（2～20001）", default="1001"))),
    "analyzer_frequency_point": Action("读取频点", (
        Field("mode", "读取方式", "choice", "maximum", FREQUENCY_POINT_MODES),
        Field("marker", "Marker 编号（1～12）", default="1"),
        Field("frequency", "目标频率 / 偏移", default="0", unit="MHz"),
        Field("target", "保存电平（dBm）", "name", "pointPower"),
        Field("frequency_target", "保存频率（Hz）", "name", "pointFrequency")),
        description="读取最大、最小、指定频率或相对当前 Marker 频率偏移的频点，输出频率和电平。"),
    "analyzer_near_peak": Action("读取指定频率附近的峰值", (
        Field("frequency", "目标频率", default="1400", unit="MHz"),
        Field("width", "搜索窗口总宽度", default="1", unit="MHz"),
        TRACE_NUMBER, REFRESH_WAIT, Field("target", "保存峰值电平（dBm）", "name", "peakPower"),
        Field("frequency_target", "保存峰值频率（Hz）", "name", "peakFrequency")),
        description="在当前已扫描曲线的目标频率窗口内取最大电平，不改变扫描范围。窗口须完整落在扫描范围内。"),
    "analyzer_find_peaks": Action("搜索频段内多个峰值", (
        Field("start", "搜索起始频率", default="1000", unit="MHz"),
        Field("stop", "搜索终止频率", default="2000", unit="MHz"),
        Field("exclude", "排除频段列表（MHz）[起点, 终点, …]", default="[]"),
        Field("threshold", "最低峰值电平", default="-100", unit="dBm"),
        Field("separation", "最小峰间距", default="0.1", unit="MHz"),
        Field("count", "最多保留峰数", default="20"), TRACE_NUMBER, REFRESH_WAIT,
        Field("target", "保存峰值电平列表（dBm）", "name", "peakPowers"), FREQUENCY_RESULT),
        description="排除主信号频段后查找局部峰值，按电平从高到低输出；无峰值时返回空列表。"),
    "analyzer_read_trace": Action("读取完整频谱曲线", (TRACE_NUMBER, REFRESH_WAIT,
        Field("target", "保存电平列表（dBm）", "name", "tracePowers"), FREQUENCY_RESULT,
        Field("save_csv", "同时保存 CSV 到电脑", "bool", False),
        Field("directory", "电脑保存目录（留空使用应用数据目录）", "directory", ""),
        Field("prefix", "文件名前缀（支持变量）", "text", "spectrum")),
        description="读取频率和电平列表，并随测试结果保留曲线；可另存 CSV。"),
    "analyzer_screenshot": Action("保存截图", (
        Field("format", "仪器截图格式", "choice", "auto", (("自动识别", "auto"), ("PNG 文件传输", "png"), ("GIF 文件传输", "gif"))),
        Field("directory", "电脑保存目录（留空使用应用数据目录）", "directory", ""),
        Field("prefix", "文件名前缀（支持变量）", "text", "screenshot"),
        Field("seconds", "传输超时", default="15", unit="s")),
        description="在仪器端保存 PNG/GIF 后传回电脑。自动按厂家与产品系列识别；未知系列可手动选格式。文件名自动附加测试项、时间和唯一编号。"),
}
for key, action in SPECTRUM_ACTIONS.items():
    ACTIONS[key] = replace(action, category="频谱仪", keywords=(key, "杂散", "谐波", "曲线", "截图"))
ACTIONS["source_sweep"] = Action("信号源配置扫频", (
    Field("start", "起始频率", default="1000", unit="MHz"),
    Field("stop", "终止频率", default="2000", unit="MHz"),
    Field("power", "输出功率", default="-40", unit="dBm"),
    Field("points", "扫描点数（2～1601）", default="101"),
    Field("dwell", "每点驻留时间", default="0.01", unit="s"),
    Field("spacing", "频率间隔", "choice", "LIN", (("线性", "LIN"), ("对数", "LOG"))),
    Field("continuous", "连续重复扫描", "bool", True),
    Field("start_immediately", "配置后启动扫描", "bool", True)), category="信号源",
    description="配置仪器内部步进扫频，RF 输出沿用已有开关状态；可先配置再开启 RF。驻留时间步进 1 ms。单次扫描时应先开启 RF。后续设置信号源频率会恢复定频。",
    keywords=("扫频", "步进", "线性", "对数", "sweep"))
SPECIAL_INSTRUMENT_ACTIONS = {*SPECTRUM_ACTIONS, "source_sweep"}


def search_actions(query="", category=None):
    words = query.casefold().split()
    return [(key, action) for key, action in ACTIONS.items() if not action.hidden
        and (not category or action.category == category)
        and all(word in " ".join((action.label, action.category, action.description, *action.keywords)).casefold() for word in words)]


def new_action(kind):
    spec = ACTIONS[kind]
    return {"action": kind, **{f.key: deepcopy(f.default) for f in spec.fields if not f.optional},
            **{key: [] for key, _label in spec.branches}}


def empty_workflow():
    return {"name": "自定义方法", "variables": {}, "steps": [], "max_steps": 10000, "timeout_seconds": 600,
        "schema_version":3,"cleanup":[new_action("source_modulation"),{**new_action("source_output"),"enabled":False},new_action("analyzer_spectrum")]}


def action_summary(node):
    if node["action"] == "group":
        return node["label"]
    values = []
    for field in ACTIONS[node["action"]].fields:
        if not spectrum_field_active(node["action"], field.key, node.get("mode")):
            continue
        value = node.get(field.key, field.default)
        if field.kind == "bool":
            value = "开启" if value else "关闭"
        elif field.kind == "choice":
            if node["action"] == "power_mode" and field.key == "mode":
                value = normalize_power_mode(value)
            value = next((label for label, data in field.choices if data == value), value)
        elif field.kind == "mapping":
            value = f"{len(value)} 项" if isinstance(value, dict) else "待校验"
        elif field.kind == "serial_frame":
            value = (value.get("template") or "待配置") if isinstance(value, dict) else "待配置"
        if not field.advanced and field.key not in {"metadata", "columns", "index", "labels", "target"}:
            values.append(f"{field.label}: {str(value)[:55]}" + (f" {field.unit}" if field.unit else ""))
    return "；".join(values).replace("\n", " ")


def expression_kind(action, field):
    if (action, field) in {("analyzer_find_peaks", "exclude"), ("analyzer_peak", "retry_window")}:
        return "list"
    if action == NOISE_FIGURE_ACTION and field == "rf_frequencies":
        return "list"
    if action == "set" or action == "read_parameter" and field == "default":
        return None
    if action in {"if", "require"}:
        return "boolean"
    if action in {"for_each", "statistic", "statistic_input"}:
        return "list"
    return "number"
