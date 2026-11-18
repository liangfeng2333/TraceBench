# 仪器驱动

这里存放信号源、频谱仪、电源和串口设备的适配器。驱动只负责通信和指令转换，
测试流程应放在 `autotesting/application`，Qt 控件操作应放在
`autotesting/presentation`。

建议每类仪器先定义抽象接口，再分别实现真实仪器和模拟仪器，方便无硬件测试。

当前 `PyVisaInstrumentConnector` 将输入的 IP 地址转换成
`TCPIP0::<IP>::inst0::INSTR`，通过 `PythonNetworkResourceManager` 显式使用随包的
`pyvisa.ResourceManager("@py")` 建立会话。
网口 VXI-11 控制不需要 NI-VISA 或 Keysight IO Libraries。USBTMC/GPIB 不属于本发布版本的免驱范围。

PyVISA-py 0.7.2 的 VXI-11 Remote/Local 通过底层 `device_remote` / `device_local` 补齐。
UDP3305S-E 不实现这两项 RPC，但可直接收发 SCPI；驱动不会借此改变键盘锁状态。
UDP3305S-E 电压和限流的 SOURce 命令必须明确写出通道编号；省略编号固定指向 CH1，即使此前已执行 INST。

测试会话通过 VISA `control_ren` 进入远控、恢复 Local，不关闭连接、不发送复位或输出开关命令。后端不支持时只记录提示，不中断测试。Agilent/Keysight X 系列、PSA/ESA 频谱仪通过 `CAL:AUTO?` 保存原模式，使用 `CAL:AUTO OFF` 暂停自动校准；结束时按原模式写回并回读核对，随后才切回 Local。保留仪器返回的模式枚举，不强制转换成开/关。未知厂商的兼容频谱仪以及未实现校准控制协议的信号源、电源，不发送猜测的校准命令。

扫描先用 `SupportedInstrumentDriverFactory.identify_role()` 匹配型号。未知型号由
`PyVisaInstrumentConnector.probe_type()` 和 `scpi_type_probe.py` 组合查询辅助分类：
信号源需频率、功率均有效；频谱仪需中心频率、频宽、参考电平均有效；电源需同一
指令组的电压、限流值均有效。支持常见 SCPI 别名和第一通道写法，不切换当前通道。
仅唯一类型匹配时分类；多类型、部分响应、非数值、NaN/Inf 以及常见 SCPI 无效值
标志均不作为自动分类依据。该结果不保证设备兼容所有测试动作。

每条设置查询单独打开临时 VISA 会话，使用不大于 500 毫秒的打开和读写超时，查询
前后用 `*IDN?` 核对响应。失败后关闭会话，身份不一致或会话异常时放弃该台设备的
自动推断。不会发出 `*RST`、`*CLS`、通道/模式切换或输出设置；不支持的查询可能
增加设备错误队列记录，不读取或清除用户原有错误队列。扫描结果保留真实型号和
分类说明，未知或冲突设备仍可手动连接。

## 指令集与型号兼容

| 连接角色 | 默认/已知指令集 | 驱动类 |
|---|---|---|
| 信号源 | Agilent E8251A | `AgilentE8251A` |
| 频谱仪 | Rohde & Schwarz FSV3030 | `RohdeSchwarzFSV3030` |
| 频谱仪 | Agilent/Keysight N9020A MXA | `KeysightN9020A` |
| 频谱仪 | Agilent/Keysight N9030A PXA | `KeysightN9030A` |
| 电源 | UNI-T UDP3305S-E | `UniTUDP3305SE` |
| 电源 | RIGOL DP832 | `RigolDP832` |

连接成功前仍会查询 `*IDN?`，但型号不再是连接白名单。已知型号使用其专属驱动；
没有专属驱动时，根据用户在连接窗口勾选的角色直接使用兼容指令集：未知信号源使用
E8251A 驱动，R&S 厂商的频谱仪优先使用 FSV3030 驱动，其余未知频谱仪使用 N9020A
驱动，完全未知的电源默认使用 DP832 驱动。
RIGOL 厂商的未知电源使用 DP832 指令集，UNI-T 厂商的未知电源使用 UDP3305S-E
指令集。真实 `*IDN?` 型号仍会保存在连接状态中。

如果未知电源实际使用 UDP3305S-E 指令集，可在装配时明确覆盖默认值：

```python
factory = SupportedInstrumentDriverFactory(
    fallback_drivers={"power_supply": UniTUDP3305SE},
)
```

只有 VISA 通信失败、`*IDN?` 无法读取或连接角色不存在时才拒绝连接。

FSV3030 使用 R&S 的 Spectrum（`SAN`）模式、Marker、迹线和 PNG 截图命令，
通过 `TRAC:X?` 读取仪器的实际频率轴。相噪流程需要 K40 选件，内置模板会用信号源
频率设置相噪载波。已有自定义相噪流程可在搜索载波前加入“设置相噪载波频率”步骤。
其他 R&S 型号的可用功能取决于设备、固件与选件。
[R&S FSV3000 用户手册](https://www.rohde-schwarz.com/uk/manual/rs-fsva3000-fsv3000-user-manual_78701-616612.html)
 · [R&S K40 相噪手册](https://www.rohde-schwarz.com/uk/manual/rs-fsv3-k40-phase-noise-user-manual_78701-616605.html)

驱动的 `configure_cw()` 和 `configure_channel()` 只设置参数并确保输出关闭，不会自动
加 RF 或电源输出。测试流程必须显式调用 `set_output(..., True)`，结束或异常退出时应在
`finally` 中关闭输出。尚未封装的厂商命令可通过驱动的 `raw_resource` 属性访问。

E8251A 兼容驱动还封装了 Delphi 程序使用的内部 ARB 多音配置；N9020A 兼容驱动封装了
PNOISE Log Plot、载波搜索、相噪偏移 Marker 和 Delta Marker。因此 IMD 步骤由单台
支持相同多音 SCPI 指令的信号源完成，不再要求第二台独立信号源。

载波搜索使用 `FREQ:CARR:SEAR;*OPC`，轮询 `*ESR?` 的完成位，默认超时上限为
18 秒。开始前读取并清除旧完成事件；等待期间检查命令/执行错误和流程取消，退出时
恢复原 VISA 超时。超时或响应异常直接报错，不继续采集相噪。完成确认只表示搜索操作
结束。已识别的 Keysight X 系列还会检查本次搜索是否报告载波缺失。N9010A 无 RF 时也可能返回
10 MHz 且没有新事件，因此自动搜索落在 10 MHz 时报告载波未确认。相噪标记读到 `9.91E+37`
或 `-1.797693135E+308` 时，流程在同一频偏等待有效读数，最多等待 5 秒，超时后报告最后一次读数并执行清理。
仍需确认输入端存在预期的载波；
对变频 DUT，频谱仪应观察 DUT 输出频率，信号源频率可能与它不同。
