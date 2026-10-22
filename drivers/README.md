# 仪器驱动

这里存放信号源、频谱仪、电源和串口设备的适配器。驱动只负责通信和指令转换，
测试流程应放在 `autotesting/application`，Qt 控件操作应放在
`autotesting/presentation`。

建议每类仪器先定义抽象接口，再分别实现真实仪器和模拟仪器，方便无硬件测试。

当前 `PyVisaInstrumentConnector` 将输入的 IP 地址转换成
`TCPIP0::<IP>::inst0::INSTR`，再通过 PyVISA 默认后端建立会话。环境中需要安装
NI-VISA 或 Keysight IO Libraries 等 VISA 实现，且其位数必须与 Python 一致。

## 指令集与型号兼容

| 连接角色 | 默认/已知指令集 | 驱动类 |
|---|---|---|
| 信号源 | Agilent E8251A | `AgilentE8251A` |
| 频谱仪 | Agilent/Keysight N9020A MXA | `KeysightN9020A` |
| 电源 | UNI-T UDP3305S-E | `UniTUDP3305SE` |
| 电源 | RIGOL DP832 | `RigolDP832` |

连接成功前仍会查询 `*IDN?`，但型号不再是连接白名单。已知型号使用其专属驱动；
没有专属驱动时，根据用户在连接窗口勾选的角色直接使用兼容指令集：未知信号源使用
E8251A 驱动，未知频谱仪使用 N9020A 驱动，完全未知的电源默认使用 DP832 驱动。
RIGOL 厂商的未知电源使用 DP832 指令集，UNI-T 厂商的未知电源使用 UDP3305S-E
指令集。真实 `*IDN?` 型号仍会保存在连接状态中。

如果未知电源实际使用 UDP3305S-E 指令集，可在装配时明确覆盖默认值：

```python
factory = SupportedInstrumentDriverFactory(
    fallback_drivers={"power_supply": UniTUDP3305SE},
)
```

只有 VISA 通信失败、`*IDN?` 无法读取或连接角色不存在时才拒绝连接。

驱动的 `configure_cw()` 和 `configure_channel()` 只设置参数并确保输出关闭，不会自动
加 RF 或电源输出。测试流程必须显式调用 `set_output(..., True)`，结束或异常退出时应在
`finally` 中关闭输出。尚未封装的厂商命令可通过驱动的 `raw_resource` 属性访问。

E8251A 兼容驱动还封装了 Delphi 程序使用的内部 ARB 多音配置；N9020A 兼容驱动封装了
PNOISE Log Plot、载波搜索、相噪偏移 Marker 和 Delta Marker。因此 IMD 步骤由单台
支持相同多音 SCPI 指令的信号源完成，不再要求第二台独立信号源。
