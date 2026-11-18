"""发布验收用仪器查询：保留输出、参数和电源选中通道。"""

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import traceback


def run_hardware_check(report_path, addresses):
    from autotesting import __version__
    from drivers.instrument_factory import SupportedInstrumentDriverFactory
    from drivers.instrument_profiles import spectrum_family
    from drivers.pyvisa_connector import PyVisaInstrumentConnector
    from drivers.rohde_schwarz_fsv3030 import RohdeSchwarzFSV3030

    destination = Path(report_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    connector = PyVisaInstrumentConnector(timeout_ms=5000)
    report = {'version': __version__, 'frozen': bool(getattr(sys, 'frozen', False)),
              'time': datetime.now(timezone.utc).isoformat(), 'instruments': [], 'success': False}
    try:
        report['backend'] = type(connector._get_resource_manager().visalib).__module__
        for role, address in addresses.items():
            record = {'role': role, 'address': address, 'success': False}
            report['instruments'].append(record)
            resource, driver, selected = None, None, None
            try:
                resource = connector.connect(address)
                driver = SupportedInstrumentDriverFactory().create(role, resource)
                record['identity'] = asdict(driver.identity)
                if role == 'signal_source':
                    def state():
                        return {'frequency_hz': driver.get_frequency_hz(),
                                'power_dbm': driver.get_power_dbm(),
                                'rf_output': driver.is_output_enabled()}
                elif role == 'spectrum_analyzer':
                    commands = ['INST:SEL?', 'SENS:FREQ:STAR?', 'SENS:FREQ:STOP?',
                                'SENS:SWE:POIN?', 'FORM:DATA?', 'INIT:CONT?', 'UNIT:POW?']
                    if isinstance(driver, RohdeSchwarzFSV3030):
                        commands.append('DISP:TRAC1:MODE?')
                    elif spectrum_family(driver.identity) == 'psa_esa':
                        commands.append('TRAC1:MODE?')
                    else:
                        commands.extend(['CONF?', 'TRAC1:UPD?', 'TRAC1:TYPE?'])

                    def state():
                        return {command: driver.query(command) for command in commands}
                else:
                    selected = driver.query('INST?').strip().upper()
                    if not re.fullmatch(r'(?:CH)?[123]', selected):
                        raise ValueError(f'电源返回无法恢复的通道：{selected!r}')

                    def state():
                        result = {}
                        for channel in (1, 2, 3):
                            result[str(channel)] = {'voltage': driver.get_voltage_setpoint(channel),
                                'current': driver.get_current_setpoint(channel),
                                'output': driver.is_output_enabled(channel)}
                        driver.write(f'INST {selected}')
                        return result

                record['state_before'] = state()
                driver.enter_remote()
                record['remote'] = 'not_required_by_device' if driver.identity.model == 'UDP3305S-E' else True
                if role == 'spectrum_analyzer':
                    trace = driver.read_spectrum_trace(1)
                    record['trace'] = {'points': len(trace.frequencies_hz),
                        'start_hz': trace.frequencies_hz[0], 'stop_hz': trace.frequencies_hz[-1]}
                    screenshot = driver.screenshot(timeout_seconds=20)
                    image = destination.with_name(destination.stem + '-spectrum.' + screenshot.extension)
                    image.write_bytes(screenshot.data)
                    record['screenshot'] = {'path': str(image), 'bytes': len(screenshot.data)}
                elif role == 'power_supply':
                    record['measurements'] = {str(channel): asdict(driver.measure_all(channel))
                                              for channel in (1, 2, 3)}
                    driver.write(f'INST {selected}')
                record['state_after'] = state()
                record['state_preserved'] = record['state_before'] == record['state_after']
                if not record['state_preserved']:
                    raise ValueError('查询验收前后仪器设置发生变化')
                record['success'] = True
            except Exception:
                record['error'] = traceback.format_exc()
            finally:
                if driver is not None:
                    try:
                        if selected is not None:
                            driver.write(f'INST {selected}')
                        driver.return_to_local()
                        record['local'] = 'not_required_by_device' if driver.identity.model == 'UDP3305S-E' else True
                    except Exception:
                        record['local_error'] = traceback.format_exc()
                        record['success'] = False
                if resource is not None:
                    resource.close()
                destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        report['success'] = all(record['success'] for record in report['instruments'])
    except Exception:
        report['error'] = traceback.format_exc()
    finally:
        connector.close()
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if report['success'] else 1
