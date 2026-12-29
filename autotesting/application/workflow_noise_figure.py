"""噪声系数流程参数、校准范围及采集结果。"""

from autotesting.application.noise_figure import NoiseFigurePlan
from autotesting.application.workflow_expressions import Expression, checked_value
from autotesting.application.workflow_inputs import resolve_inputs
from autotesting.application.workflow_modules import resolve_parameters, walk_nodes
from autotesting.domain.models import ConfigurationError
from autotesting.domain.test_results import MeasurementPoint


NOISE_FIGURE_ACTION = "analyzer_noise_figure"
NOISE_FIGURE_FIELDS = ("rf_frequencies", "lo_frequency", "averages")
NOISE_FIGURE_OUTPUTS = {
    "frequency_target": "输入 RF（Hz）",
    "if_frequency_target": "输出 IF（Hz）",
    "target": "噪声系数（dB）",
    "gain_target": "增益（dB）",
}


def noise_figure_plan(node, inputs):
    values = []
    for key in NOISE_FIGURE_FIELDS:
        try:
            values.append(Expression(node[key], inputs).evaluate(inputs))
        except (ConfigurationError, KeyError) as exc:
            raise ConfigurationError(f"NF 频点、本振和平均次数须使用固定值或流程输入，以便提前校准：{exc}") from exc
    return NoiseFigurePlan.from_values(*values)


def noise_figure_plans(item):
    if item.step != "testWorkflowSteps":
        return ()
    workflow = item.parameters.get("Workflow", {})
    try:
        nodes = [node for node in walk_nodes(workflow) if node["action"] == NOISE_FIGURE_ACTION]
    except (AttributeError, KeyError, TypeError) as exc:
        raise ConfigurationError("流程结构无效，无法提取 NF 校准频点") from exc
    if not nodes:
        return ()
    inputs = resolve_inputs(workflow, item.parameters.get("WorkflowInputs"))
    return tuple((item.name if len(nodes) == 1 else f"{item.name} · NF {index}", noise_figure_plan(node, inputs))
                 for index, node in enumerate(nodes, 1))


def execute_noise_figure(runner, node, record):
    from autotesting.application.rf_test_steps import _passes_bounds
    from autotesting.application.workflow_primitives import bounds

    plan = noise_figure_plan(node, runner.inputs)
    mode, lower, upper = bounds(resolve_parameters(node.get("parameters", {}), runner.variables))
    context = runner.context
    service = context.noise_figure
    if service is None:
        raise ConfigurationError("噪声系数服务未初始化")
    runner.check()
    analyzer = context.require_spectrum_analyzer()
    runner.touched_instruments.add("spectrum_analyzer")
    calibration, correction, just_loaded = service.prepare(
        analyzer, plan, context.front_attenuation_db, context.analyzer_amplitude_offset_db)
    manual_state = calibration.state_path
    readings = service.measure(analyzer, plan, correction, runner.check, just_loaded=just_loaded)
    status = service.calibration_for(analyzer, plan, correction.fixture_id).status
    warning = status != "CAL"
    measured_plan = calibration.state_plan or plan
    runner.check()
    noise_values, gain_values = zip(*readings, strict=True)
    outputs = {
        "frequency_target": list(measured_plan.rf_hz), "if_frequency_target": list(measured_plan.if_hz),
        "target": list(noise_values), "gain_target": list(gain_values),
    }
    runner.variables.update({node[field]: checked_value(values) for field, values in outputs.items()})
    for rf, intermediate, (noise, gain) in zip(measured_plan.rf_hz, measured_plan.if_hz, readings, strict=True):
        passed = _passes_bounds(noise, lower, upper, mode) if not warning and (lower is not None or upper is not None) else None
        point = MeasurementPoint(f"{rf / 1e6:g} MHz", noise, "dB", upper if upper is not None else lower, passed, {
            "frequency_hz": rf, "if_frequency_hz": intermediate, "gain_db": gain,
            "minimum": lower, "maximum": upper, "nf_calibration_status": status,
        })
        runner.measurements.append(point)
        context.record_measurement(point)
    worst = max(range(len(noise_values)), key=noise_values.__getitem__)
    record["detail"] = (f"{len(noise_values)} 点，最差 NF {noise_values[worst]:.3f} dB"
                        f" @ {measured_plan.rf_hz[worst] / 1e6:g} MHz，对应增益 {gain_values[worst]:.3f} dB")
    if warning:
        record["detail"] += f" · {status}，仅供参考"
        runner.collected_metadata.setdefault("nf_warnings", []).append(f"LO {plan.lo_hz / 1e6:g} MHz · {status}")
    register = getattr(calibration.token, "register", None) if manual_state else None
    calibrated_at = calibration.completed_at.isoformat(timespec="seconds")
    if manual_state:
        # 外部 State 只知道载入时间，不能把它当作实际校准时间。
        calibrated_at = next((saved.timestamp[:19] for rows in service.settings.history.values()
                              for saved in rows if saved.path == manual_state), None)
    elif not calibration.restorable and service.supports_state_recall(analyzer):
        calibrated_at = None
    runner.collected_metadata.update({
        "nf_summary": record["detail"],
        "frequency_hz": measured_plan.rf_hz[worst], "gain_db_at_worst_nf": gain_values[worst],
        "nf_averages": measured_plan.averages,
        "nf_fixture_id": correction.fixture_id,
        "nf_calibration_status": status,
        "nf_calibrated_at": calibrated_at,
        "nf_state_loaded_at": calibration.completed_at.isoformat(timespec="seconds") if manual_state else None,
        "nf_state_file": getattr(calibration.token, "state_file", None),
        "nf_state_register": register,
        "nf_applied_front_loss_db": None if manual_state else correction.front_db,
        "nf_applied_rear_loss_db": None if manual_state else correction.rear_db,
    })
