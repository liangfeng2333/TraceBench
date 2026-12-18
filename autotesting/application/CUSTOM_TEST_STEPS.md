# 自定义射频测试项目指南

本文说明如何为本程序增加一个新的测试项目，包括 YAML 配置、Python 测试函数、结果
判定、仪器控制和安全退出。自定义步骤集中写在同目录的
`custom_test_steps.py`，不需要修改步骤注册表。

## 1. 自定义步骤怎样被调用

项目 YAML 中每个测试项都有一个 `steps` 字段：

```yaml
testProgress:
  - custom_gain_1:
      name: CustomGain1.4GHz
      steps: testCustomGain
      SSFreq: 1400
      SSPow: -40
      SAMidFreq: 29000
      SASpan: 5
      SARLEV: 35
      idealValue: 65
      LimitMode: minimum
      SettlingTime: 0.6
```

程序启动时会自动导入 `custom_test_steps.py`。其中以 `@test_step` 声明的函数会成为
可用步骤，因此上面的 `steps: testCustomGain` 会调用同名 Python 函数。

测试项 ID `custom_gain_1` 必须在同一项目内唯一；`name` 是主窗口表格中显示的名称。
项目中的测试项默认按照 YAML 的先后顺序执行。操作员可在“选择参数”窗口右侧拖动测试项，
临时改变界面显示和实际执行顺序；该顺序不会改写 YAML，也不会改变最终保存表格的固定列
顺序。存在 `find_result()` 依赖时，必须保证被依赖测试项排在计算步骤之前。

一个 YAML 文件可以包含多个产品配置，各配置使用 `---` 分隔。每个文档都必须有唯一的
`project.name`。导入后主窗口“选择配置”菜单会显示这些名称，切换后只执行当前配置的
`testProgress`：

```yaml
---
project:
  name: Demo-LNB
  version: 1.0.0
testProgress: []
---
project:
  name: Demo-BUC
  version: 1.0.0
testProgress: []
```

## 2. 最简单的自定义函数

在 `custom_test_steps.py` 中加入：

```python
from autotesting.application.rf_test_steps import test_step


@test_step(required_parameters=("idealValue",))
def testFixedExample(item, context):
    value = 66.5
    return value, "dB"
```

对应 YAML：

```yaml
- fixed_example:
    name: FixedExample
    steps: testFixedExample
    idealValue: 65
    LimitMode: minimum
```

返回 `(66.5, "dB")` 后，程序会读取 YAML 的 `idealValue` 和 `LimitMode` 自动判定。

装饰器有三种写法：

```python
@test_step
def testA(item, context): ...          # YAML 名称为 testA

@test_step()
def testB(item, context): ...          # YAML 名称为 testB

@test_step("testYamlName")
def internal_name(item, context): ...  # YAML 名称为 testYamlName
```

`required_parameters` 用来在连接仪器之前预检 YAML：

```python
@test_step(required_parameters=("SSFreq", "SSPow", "idealValue"))
```

缺少任一参数时，配置预检会直接指出测试项和参数名。

## 3. 完整的仪器测试示例

下面的例子使用信号源和频谱仪测量变频增益。测试过程使用频谱仪连续扫频，禁止调用
`single_sweep()`。参数改变后通过 `context.sleep()` 等待仪器完成刷新，然后读取 Marker。

```python
from autotesting.application.rf_test_steps import (
    MHZ,
    StepParameters,
    numeric_result,
    test_step,
)


@test_step(
    required_parameters=(
        "SSFreq",
        "SSPow",
        "SAMidFreq",
        "SASpan",
        "SARLEV",
        "idealValue",
    )
)
def testCustomGain(item, context):
    p = StepParameters(item)
    source = context.require_signal_source()
    analyzer = context.require_spectrum_analyzer()

    source_frequency_hz = p.positive("SSFreq") * MHZ
    source_power_dbm = p.number("SSPow")
    output_frequency_hz = p.positive("SAMidFreq") * MHZ
    settling_time = p.non_negative("SettlingTime", 0.6)

    context.check_cancelled()
    source.preset()
    analyzer.preset()
    source.configure_cw(source_frequency_hz, source_power_dbm)
    source.set_modulation_output(False)

    analyzer.select_spectrum_analyzer()
    analyzer.set_center_frequency_hz(output_frequency_hz)
    analyzer.set_span_hz(p.positive("SASpan") * MHZ)
    analyzer.set_reference_level_dbm(p.number("SARLEV"))
    analyzer.set_amplitude_offset_db(context.analyzer_amplitude_offset_db)
    analyzer.set_continuous_sweep(True)

    try:
        source.set_output(True)
        context.settle(settling_time)
        context.check_cancelled()
        marker = analyzer.peak_marker()
        gain_db = round(marker.amplitude_dbm - source_power_dbm, 3)
        return numeric_result(
            item,
            gain_db,
            "dB",
            minimum=p.number("idealValue"),
            metadata={
                "marker_frequency_hz": marker.frequency_hz,
                "output_power_dbm": marker.amplitude_dbm,
            },
        )
    finally:
        # 无论通过、失败、取消还是通信异常，都必须关闭本步骤打开的 RF。
        try:
            source.set_modulation_output(False)
        finally:
            source.set_output(False)
```

重要规则：

- 测试步骤不要调用 `single_sweep()`；设置连续扫频后等待合适时间，再读取 Marker。
- 任何由步骤打开的 RF 或电源输出，都必须在 `finally` 中关闭。
- 不要在测试步骤中调用仪器的 `close()`；连接只由连接窗口的“断开”按钮关闭。
- 使用 `context.sleep()`，不要直接使用 `time.sleep()`，这样模拟测试可以跳过真实等待。
- 耗时循环中调用 `context.check_cancelled()`，使停止测试可以及时生效。
- 主窗口后级衰减补偿值在 `context.analyzer_amplitude_offset_db`，应写入频谱仪
  `set_amplitude_offset_db()`。
- 前级衰减值在 `context.front_attenuation_db`，增益计算的输入功率为信号源功率减去
  输入路径损耗和前级衰减；IMD3、功率/P1dB 只使用后级衰减补偿。

## 4. 电源测试示例

`context.require_power_supply()` 会返回当前连接的 UDP3305S-E 或 DP832 兼容驱动，两者
使用相同的主要控制函数。

```python
from autotesting.application.rf_test_steps import StepParameters, numeric_result, test_step


@test_step(
    required_parameters=(
        "Channel",
        "VoltageV",
        "CurrentLimitA",
        "MaxCurrentA",
    )
)
def testSupplyCurrent(item, context):
    p = StepParameters(item)
    supply = context.require_power_supply()
    channel = p.integer("Channel")

    supply.configure_channel(
        channel,
        p.non_negative("VoltageV"),
        p.non_negative("CurrentLimitA"),
    )
    try:
        supply.set_output(channel, True)
        context.settle(p.non_negative("SettlingTime", 0.5))
        context.check_cancelled()
        measurement = supply.measure_all(channel)
        return numeric_result(
            item,
            measurement.current_a,
            "A",
            maximum=p.non_negative("MaxCurrentA"),
            metadata={
                "voltage_v": measurement.voltage_v,
                "power_w": measurement.power_w,
            },
        )
    finally:
        supply.set_output(channel, False)
```

对应 YAML：

```yaml
- supply_current:
    name: SupplyCurrent
    steps: testSupplyCurrent
    Channel: 1
    VoltageV: 12
    CurrentLimitA: 1.0
    MaxCurrentA: 0.5
    SettlingTime: 0.5
```

## 5. 读取 YAML 参数

推荐始终使用 `StepParameters(item)`，它会检查类型、有限数值和范围，并生成包含测试项
名称的中文错误信息。

| 函数 | 用途 |
|---|---|
| `number(name, default=None)` | 读取有限浮点数；没有默认值时参数必填 |
| `positive(name, default=None)` | 读取大于 0 的数值 |
| `non_negative(name, default=None)` | 读取大于或等于 0 的数值 |
| `integer(name, default=None)` | 读取整数 |
| `text(name, default=None)` | 读取非空字符串 |
| `number_list(name)` | 读取非空数值列表 |
| `string_list(name)` | 读取非空字符串列表 |
| `mapping_list(name)` | 读取非空 YAML 对象列表 |
| `has(name)` | 判断参数是否存在 |

项目约定：`SSFreq`、`SAFreq`、`SAMidFreq`、`SASpan` 使用 MHz；名称带 `Hz` 的参数
使用 Hz；RF 功率使用 dBm；电源电压、电流、功率分别使用 V、A、W。

## 6. 自定义函数可以返回什么

### 返回数值

```python
return -80.5
```

如果 YAML 配置了 `idealValue`，会按 `LimitMode` 自动判定。单位可用 YAML 的 `Unit`
或 `unit` 设置。

### 返回数值和单位

```python
return -80.5, "dBc/Hz"
```

### 返回布尔值

```python
return measured_value <= limit
```

用于只关心通过或不通过、不需要在表格中记录数值的步骤。

### 使用 `numeric_result()`

```python
return numeric_result(
    item,
    value=12.3,
    unit="dBm",
    minimum=10,
    maximum=15,
    message="输出功率在允许范围内",
    metadata={"temperature_c": 25.0},
)
```

`minimum`、`maximum` 可以单独使用，也可以同时使用。

### 返回完整 `TestResult`

需要保存多个测量点时可直接构造结果：

```python
from autotesting.domain.test_results import MeasurementPoint, TestResult, TestStatus

points = (
    MeasurementPoint("100 Hz", -65.2, "dBc/Hz", -63, True, {"offset_hz": 100}),
    MeasurementPoint("1 kHz", -75.1, "dBc/Hz", -73, True, {"offset_hz": 1000}),
)
return TestResult(
    item_id=item.item_id,
    name=item.name,
    step_name=item.step,
    status=TestStatus.PASSED,
    value=-2.1,
    unit="dB margin",
    expected=[-63, -73],
    measurements=points,
    message="两个相噪点均通过",
)
```

只有内置步骤名 `testPNSteps` 会被主窗口按 `PNOffsetsHz` 配置的偏移点展开成对应列。
其他自定义步骤即使返回多个 `MeasurementPoint`，默认仍对应一个主表格单元格。

## 7. TestExecutionContext 可用功能

| 函数/属性 | 用途 |
|---|---|
| `require_signal_source()` | 获取 E8251A 兼容信号源驱动；未连接时抛出明确错误 |
| `require_spectrum_analyzer()` | 获取当前连接的频谱仪驱动 |
| `require_power_supply()` | 获取 UDP3305S-E 或 DP832 兼容电源驱动 |
| `find_result(reference)` | 按测试项 ID 或唯一显示名称读取之前的测试结果 |
| `results_by_id` | 当前测试轮已经完成的全部结果映射 |
| `analyzer_amplitude_offset_db` | 主窗口后级衰减补偿值，写入频谱仪 |
| `front_attenuation_db` | 主窗口前级衰减补偿值，用于增益计算 |
| `measurement_delay_seconds` | 主窗口设置的额外测试延时，单位秒 |
| `settle(seconds)` | 仪器指令发出后、读取测量值前的等待；自动叠加测试延时 |
| `sleep(seconds)` | 不叠加测试延时的普通等待入口 |
| `check_cancelled()` | 检查用户是否请求停止测试 |

依赖前一项结果的示例：

```python
@test_step(required_parameters=("ReferenceItem",))
def testCalculatedValue(item, context):
    p = StepParameters(item)
    previous = context.find_result(p.text("ReferenceItem"))
    if previous.value is None:
        raise ValueError("依赖项没有数值")
    return previous.value + 1.0, previous.unit
```

YAML 中必须把被依赖项放在此步骤之前。

## 8. 所有仪器共有的控制函数

四种驱动都继承 `ScpiInstrument`，具有以下公共接口：

| 函数/属性 | 说明 |
|---|---|
| `identity` | `InstrumentIdentity`，包含厂商、型号、序列号、固件和原始 `*IDN?` |
| `resource_name` | 当前 VISA 资源名称 |
| `raw_resource` | 原始 PyVISA 资源；仅在驱动尚未封装某项能力时使用 |
| `write(command)` | 发送原始 SCPI 命令 |
| `read()` | 读取字符串响应 |
| `query(command)` | 发送查询并返回字符串 |
| `query_float(command)` | 发送查询并返回浮点数 |
| `query_values(command)` | 发送查询并解析逗号分隔数值列表 |
| `reset()` | 发送 `*RST` |
| `clear_status()` | 发送 `*CLS` |
| `wait_for_operation_complete()` | 查询 `*OPC?` |
| `system_error()` | 查询一条 `SYST:ERR?` |
| `drain_errors(maximum=20)` | 连续读取仪器错误队列 |
| `close()` | 关闭 VISA 会话；测试步骤中禁止调用 |

需要临时发送未封装命令时，优先使用驱动的 `write()`、`query()`，不要绕过锁直接操作
`raw_resource`。

## 9. Agilent E8251A 兼容信号源

未知型号信号源连接成功后，也会使用这一组兼容函数。

| 函数 | 说明 |
|---|---|
| `preset()` | 发送 `SYST:PRES` |
| `configure_cw(frequency_hz, power_dbm)` | 先关闭 RF，再配置 CW 频率和功率，不自动打开输出 |
| `set_frequency_hz(frequency_hz)` | 设置 CW 频率，单位 Hz |
| `get_frequency_hz()` | 读取频率，返回 Hz |
| `set_power_dbm(power_dbm)` | 设置输出功率，单位 dBm |
| `get_power_dbm()` | 读取输出功率，返回 dBm |
| `set_output(enabled)` | 打开或关闭 RF 输出 |
| `is_output_enabled()` | 查询 RF 是否打开 |
| `set_modulation_output(enabled)` | 打开或关闭调制输出 |
| `configure_multitone_arb(spacing_hz, tone_count=2)` | 配置内部 ARB 多音及音调间隔 |

当前驱动校验范围：频率 250 kHz～20 GHz，功率 -136～30 dBm，多音数量 2～64。实际
仪器选件和被测件安全范围可能更窄，配置时应采用更严格的现场限制。

## 10. Agilent/Keysight N9020A 兼容频谱仪

| 函数 | 说明 |
|---|---|
| `preset()` | 发送 `SYST:PRES` |
| `select_spectrum_analyzer()` | 切换到普通频谱分析 `SA` 模式 |
| `select_phase_noise()` | 切换到 `PNOISE` 相噪应用 |
| `set_center_frequency_hz(value)` / `get_center_frequency_hz()` | 设置/读取中心频率，Hz |
| `set_span_hz(value)` / `get_span_hz()` | 设置/读取 Span，Hz |
| `set_reference_level_dbm(value)` / `get_reference_level_dbm()` | 设置/读取参考电平，dBm |
| `set_amplitude_offset_db(value)` / `get_amplitude_offset_db()` | 设置/读取外部衰减补偿，dB |
| `set_resolution_bandwidth_hz(value, auto=False)` | 设置 RBW；`auto=True` 时启用自动 RBW |
| `set_video_bandwidth_hz(value, auto=False)` | 设置 VBW；`auto=True` 时启用自动 VBW |
| `set_continuous_sweep(enabled)` | 打开或关闭连续扫频；本项目测试应设置为 `True` |
| `peak_marker(marker=1)` | Marker 搜峰，返回 `SpectrumMarker(frequency_hz, amplitude_dbm)` |
| `reset_marker_mode(marker=1)` | 退出 Delta 等 Marker 模式 |
| `marker_at(frequency_hz, marker=1)` | 在绝对频率处读取 Marker |
| `noise_marker_at(frequency_hz, marker=1)` | 普通 SA 模式读取归一化噪声密度 dBm/Hz |
| `delta_marker_at_offset(offset_hz, marker=1)` | 在相对频偏处读取 Delta Marker 电平 |
| `trace_data_dbm(trace=1)` | 读取指定 Trace 的数值列表 |

相噪 Log Plot 专用函数：

| 函数 | 说明 |
|---|---|
| `configure_phase_noise_log_plot()` | 发送 `CONF:LPL` |
| `set_phase_noise_decade_table(enabled)` | 显示或关闭 decade table |
| `set_phase_noise_averaging(enabled)` | 打开或关闭相噪平均 |
| `search_phase_noise_carrier(timeout_seconds=18.0, check_cancelled=None)` | 搜索相噪载波并等待仪器确认完成；超时或状态异常时报错，可注入取消检查 |
| `position_phase_noise_marker(offset_hz, marker=1)` | 把相噪 Marker 移到指定偏移 |
| `read_phase_noise_marker(marker=1)` | 读取当前位置相噪，dBc/Hz |
| `phase_noise_marker_at(offset_hz, marker=1)` | 定位并立即读取；需要等待稳定时应拆成上面两个调用 |

驱动中仍保留旧的 `single_sweep()` 作为底层兼容接口，但本项目所有内置测试和新增自定义
测试均禁止使用它。应保持连续扫频，通过合理等待保证 Trace 和 Marker 已刷新。

## 11. RIGOL DP832 电源

| 函数 | 说明 |
|---|---|
| `configure_channel(channel, voltage_v, current_a)` | 关闭该通道输出，再设置电压和限流 |
| `set_voltage(channel, voltage_v)` / `get_voltage_setpoint(channel)` | 设置/读取电压设定值 |
| `set_current(channel, current_a)` / `get_current_setpoint(channel)` | 设置/读取限流设定值 |
| `set_output(channel, enabled)` | 打开或关闭通道输出 |
| `is_output_enabled(channel)` | 查询通道输出状态 |
| `measure_voltage(channel)` | 实测电压，V |
| `measure_current(channel)` | 实测电流，A |
| `measure_power(channel)` | 实测功率，W |
| `measure_all(channel)` | 返回 `PowerMeasurement(voltage_v, current_a, power_w)` |
| `set_over_voltage_protection(channel, voltage_v, enabled=True)` | 设置 OVP 及其开关 |
| `set_over_current_protection(channel, current_a, enabled=True)` | 设置 OCP 及其开关 |

DP832 支持 CH1～CH3；当前驱动限制为 CH1/CH2 0～32 V（独立和同步跟踪）、CH3 0～5 V，各通道最大
3 A。

## 12. UNI-T UDP3305S-E 电源

| 函数 | 说明 |
|---|---|
| `select_channel(channel)` | 显式选择 CH1、CH2 或 CH3 |
| `configure_channel(channel, voltage_v, current_a)` | 关闭该通道输出，再设置电压和限流 |
| `set_voltage(channel, voltage_v)` / `get_voltage_setpoint(channel)` | 设置/读取电压设定值 |
| `set_current(channel, current_a)` / `get_current_setpoint(channel)` | 设置/读取限流设定值 |
| `set_output(channel, enabled)` | 打开或关闭通道输出 |
| `is_output_enabled(channel)` | 查询通道输出状态 |
| `measure_voltage(channel)` | 实测电压，V |
| `measure_current(channel)` | 实测电流，A |
| `measure_power(channel)` | 实测功率，W；CH3 由实测 V×I 计算 |
| `measure_all(channel)` | 返回 `PowerMeasurement(voltage_v, current_a, power_w)` |
| `set_over_voltage_protection(channel, voltage_v, enabled=True)` | 设置 OVP 及其开关 |
| `set_over_current_protection(channel, current_a, enabled=True)` | 设置 OCP 及其开关 |

UDP3305S-E 可编程通道为 CH1～CH3；固定 5 V USB 输出 CH4 不暴露。当前驱动限制为
独立 CH1/CH2 0～33 V、最大 5 A，CH3 0～6 V、最大 3 A，并联 PARA 可下发 32 V，电压上限由仪器处理，总限流最大 10 A。

## 13. 完成后的检查步骤

1. 将函数写入 `custom_test_steps.py`。
2. 在产品 YAML 中增加测试项，并确保 `steps` 与装饰器注册名称完全一致。
3. 确保被依赖项目位于当前项目之前。
4. 调用 `TestExecutionService.validate_configuration()` 做纯配置预检。
5. 使用模拟仪器为循环条件、上下限、异常路径和输出关闭编写单元测试。
6. 上真实仪器前核对频率、功率、电压、电流、等待时间和被测件安全上限。
7. 实测时确认所有测试均保持连续扫频，没有调用 `single_sweep()`。
