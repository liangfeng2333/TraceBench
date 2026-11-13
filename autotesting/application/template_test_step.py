"""旧 steps 名称的兼容入口：测量执行统一交给可编辑流程模板。"""

from dataclasses import replace

from autotesting.application.method_templates import module_template
from autotesting.application.workflow_modules import walk_nodes
from autotesting.domain.models import TestItem


def execute_template(item, context, method):
    from autotesting.application.workflow_test_step import WorkflowTestStep
    workflow = module_template(method)
    names = {spec["name"] for spec in workflow["inputs"]}
    values = {key: value for key, value in item.parameters.items() if key in names}
    numeric_names = {spec["name"] for spec in workflow["inputs"] if spec["type"] == "number"}
    for key in values.keys() & numeric_names:
        values[key] = float(values[key])
    if "PNOffsetsHz" in values:
        values["PNOffsetsHz"] = [float(value) for value in values["PNOffsetsHz"]]
    if "LimitMode" in values:
        values["LimitMode"] = str(values["LimitMode"]).strip().lower()
    if "PowerStatistic" in values:
        values["PowerStatistic"] = str(values["PowerStatistic"]).strip()
    if "CalcItem" in values:
        values["CalcItem"] = [str(value).strip() for value in values["CalcItem"]]
    if method == "testGainSteps" and values.get("GainPoints") == []:
        values.pop("GainPoints")
    if method == "testIMDSteps":
        values.setdefault("IMDTargetPower", 36)
    if method in {"testGainSteps", "testPowerSteps", "testIMDSteps"}:
        for kind in ("RBW", "VBW"):
            values[f"SA{kind}Auto"] = f"SA{kind}Hz" not in item.parameters or item.parameters.get(f"SA{kind}Auto", False)
        # 旧参数未给带宽数值时始终自动；测量点先覆盖基础配置再决定实际模式。
        if "GainPoints" in values:
            values["GainPoints"] = [dict(point, **{
                f"SA{kind}Auto": f"SA{kind}Hz" not in {**item.parameters, **point}
                    or point.get(f"SA{kind}Auto", item.parameters.get(f"SA{kind}Auto", False))
                for kind in ("RBW", "VBW")}) for point in values["GainPoints"]]
            for point in values["GainPoints"]:
                for key in point.keys() & numeric_names:
                    point[key] = float(point[key])
    if method == "testPowerConsumptionSteps":
        from autotesting.application.rf_test_steps import power_channels
        values["PowerChannels"] = power_channels(item)
    thresholds = {key: item.parameters[key] for key in ("idealValue", "LowerLimit", "UpperLimit", "LimitMode") if key in item.parameters}
    thresholds["LimitMode"] = str(thresholds.get("LimitMode", "minimum" if method in {"testGainSteps", "testPowerSteps"} else "maximum")).strip().lower()
    if method == "testIMDSteps":
        thresholds.setdefault("LowerLimit", -35)
    for node in walk_nodes(workflow):
        if method == "testPowerConsumptionSteps" and node["action"] == "collect" and "PowerSamplePoint" in item.parameters:
            node["parameters"]["PowerSamplePoint"] = item.parameters["PowerSamplePoint"]
        if node["action"] == "validate_parameters":
            node["parameters"] = {key: value for key, value in item.parameters.items()
                if key in names or key in {"LowerLimit", "UpperLimit"}}
            if node["parameters"].get("GainPoints") == []:
                node["parameters"].pop("GainPoints")
        if node["action"] in {"sample", "result"} and node["parameters"]:
            node["parameters"] = thresholds
    selected = TestItem(item.item_id, {"name": item.name, "steps": "testWorkflowSteps",
        "Workflow": workflow, "WorkflowInputs": values})
    result = WorkflowTestStep().execute(selected, context)
    return replace(result, step_name=item.step)
