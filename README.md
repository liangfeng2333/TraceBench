# TraceBench

基于 Python 和 PySide6 的射频自动化测试桌面应用。通过 PyVISA 控制信号源、频谱分析仪和电源，支持 YAML 测试流程、曲线查看和结果导出。

## 快速启动

在 Windows PowerShell 中使用 Python 3.12，从仓库根目录运行以下命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m autotesting
```

首次启动会载入 [示例项目](configs/examples/project.example.yaml)。可先离线浏览流程。连接设备并执行前，请根据仪器和被测件核对频率、功率、电源及衰减设置。示例参数仅供演示。

## 配置与开发

- [流程编辑与项目导入](autotesting/application/WORKFLOWS.md)
- [驱动与仪器支持](drivers/README.md)
- [示例配置](configs/examples/)

在仓库根目录运行 `./scripts/verify.ps1 -Python .\.venv\Scripts\python.exe` 可编译源码并执行公开测试。

源码运行数据默认保存在 logs/，可用 AUTOTESTING_DATA_DIR 指定其他目录。公开版不附带实际产品库、内部 Word 模板、采集记录或依赖这些文件的测试。导出 Word 报告时请使用自己的模板。

## 许可证

项目采用 [MIT 许可证](LICENSE)。第三方依赖遵循各自的许可证。
