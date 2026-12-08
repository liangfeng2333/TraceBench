"""复制流程子树时分配独立变量和结果列，并重连副本内部的引用。"""

from copy import deepcopy
import re
from uuid import uuid4

from autotesting.application.workflow_schema import ACTIONS
from autotesting.application.workflow_noise_figure import NOISE_FIGURE_OUTPUTS


def walk_steps(nodes):
    for node in nodes:
        yield node
        for key, _ in ACTIONS[node['action']].branches:
            yield from walk_steps(node.get(key, []))


def clone_steps(nodes, workflow, variables):
    copied = deepcopy(nodes)
    names = {}
    for node in walk_steps(copied):
        for key in (*NOISE_FIGURE_OUTPUTS, 'variable', 'totals_target'):
            if node.get(key) and not (key == 'target' and node['action'] == 'append'):
                old = node[key]
                names.setdefault(old, old[:43] + '_copy_' + uuid4().hex[:10])
    for node in walk_steps(copied):
        if node['action'] == 'for_table':
            table = next((s for s in workflow.get('inputs', []) if s['name'] == node['source']), {})
            old = node['variable']
            for column in table.get('columns', []):
                names[old + '_' + column['name']] = names[old] + '_' + column['name']
    pattern = re.compile(r'\b(' + '|'.join(re.escape(key) for key in sorted(names, key=len, reverse=True)) + r')\b') if names else None

    def expression(value):
        return pattern.sub(lambda match: names[match[0]], value) if pattern else value

    def bindings(value):
        if isinstance(value, dict):
            return {key: bindings(child) for key, child in value.items()}
        if isinstance(value, list):
            return [bindings(child) for child in value]
        if isinstance(value, str) and value.startswith('${') and value.endswith('}'):
            return '${' + expression(value[2:-1]) + '}'
        return value

    for node in walk_steps(copied):
        for field in ACTIONS[node['action']].fields:
            value = node.get(field.key)
            if field.kind == 'mapping':
                node[field.key] = bindings(value)
            elif field.kind == 'serial_frame' and isinstance(value, dict) and isinstance(value.get('fields'), dict):
                for rule in value['fields'].values():
                    if isinstance(rule, dict) and rule.get('kind') == 'value' and isinstance(rule.get('expression'), str):
                        rule['expression'] = expression(rule['expression'])
            elif isinstance(value, str):
                if field.kind in {'expression', 'name', 'bool'} or field.key == 'totals_target':
                    node[field.key] = expression(value)
                elif value.startswith('${') and value.endswith('}'):
                    node[field.key] = bindings(value)
                elif field.kind == 'text':
                    node[field.key] = re.sub(r'\{([A-Za-z][A-Za-z0-9_]*)(:[^{}]*)?\}',
                        lambda m: '{' + names.get(m[1], m[1]) + (m[2] or '') + '}', value)
        if 'column_key' in node:
            node['column_key'] = 'column_' + uuid4().hex[:10]
        if node['action'] == 'record':
            node['key'] = 'column_' + uuid4().hex[:10]
        if node['action'] == 'power_sample':
            node['point'] = node['point'][:82] + ' 副本 ' + uuid4().hex[:10]
    initial = {names[key]: deepcopy(value) for key, value in variables.items() if key in names}
    return copied, initial


def remap_item_references(value, replacements):
    """只重连测试项依赖；普通名称、文本和表达式保持原值。"""
    if isinstance(value, list):
        return [remap_item_references(child, replacements) for child in value]
    if not isinstance(value, dict):
        return deepcopy(value)
    result = {key: remap_item_references(child, replacements) for key, child in value.items()}
    if isinstance(value.get('CalcItem'), list):
        result['CalcItem'] = [replacements.get(key, key) for key in value['CalcItem']]
    if value.get('action') in {'dependency_value', 'dependency_values'}:
        result['reference'] = replacements.get(value['reference'], value['reference'])
    if value.get('type') == 'references' and isinstance(value.get('default'), list):
        result['default'] = [replacements.get(key, key) for key in value['default']]
    return result
