"""用户自定义测试步骤。

在本文件中增加一个函数，YAML 的 ``steps`` 直接填写函数名即可，不需要修改注册表。
最小示例（取消注释并按实际仪器指令修改）：

    from autotesting.application.rf_test_steps import (
        StepParameters,
        TestExecutionContext,
        test_step,
    )
    from autotesting.domain.models import TestItem

    @test_step(required_parameters=("SSFreq", "idealValue"))
    def testMyGain(item: TestItem, context: TestExecutionContext):
        p = StepParameters(item)
        source = context.require_signal_source()
        source.set_frequency_hz(p.positive("SSFreq") * 1_000_000)
        value = 66.5  # 替换为实际仪器测量值
        return value, "dB"  # 自动使用 YAML 的 idealValue/LimitMode 判定

对应 YAML：

    steps: testMyGain
    SSFreq: 1400
    idealValue: 65
    LimitMode: minimum
"""

# 此文件特意不提供占位步骤，避免它出现在正式项目的可用测试项中。
