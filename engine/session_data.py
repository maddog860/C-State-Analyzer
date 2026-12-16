"""Versioned, privacy-filtered presentation data from an existing capture.

No host queries, file writes, authentication or additional sampling here.
Do not serialize the raw capture dictionary: it contains local task detail.
"""
import json
from extended_data import workload_data, platform_data, interrupt_data, graphics_data, battery_data
from signatures import rows_for, assess, known_smc_matches
from signature_library import evaluate
from telemetry import mean_pairs, PACKAGE_STATES
from version import VERSION

SCHEMA_VERSION = 1


def is_ventura(info):
    return (info.get('version') or '').split('.', 1)[0] == '13'


def package_residency(row, sample, ventura):
    """Complete package sets export as before; on Ventura, partial sets stay visible (missing = null)."""
    if row['pkg'] is not None:
        return {f'c{k}': row['pkg'].get(k) for k in sorted(PACKAGE_STATES)}
    if ventura and not sample['duplicate'] and set(sample['packages']) == {0}:
        states = sample['packages'][0]['states']
        return {f'c{k}': states.get(k) for k in sorted(PACKAGE_STATES)}
    return {f'c{k}': None for k in sorted(PACKAGE_STATES)}


def summary_data(c):
    """One source of summary values for the Terminal and future GUI."""
    rows = rows_for(c['samples'], c['physical'], c['logical'])
    info = c['info']
    ventura = is_ventura(info)
    status, notes = assess(rows, info.get('version', ''),
                           c['platform'].get('Selected loaded sensor/graphics drivers', {}))
    power, method = mean_pairs([(s['power'], s['seconds']) for s in c['samples']
                                if not s['duplicate'] and s['packages'] and s['power'] is not None])
    cpu, _ = mean_pairs([(r['cpu'], r['seconds']) for r in rows
                         if r['cpu'] is not None and r['screen'] != 'capacity inconsistent'])
    data = {
        'schema_version': SCHEMA_VERSION,
        'analyzer_version': VERSION,
        'host': {'os_version': info.get('version'), 'os_build': info.get('build'),
                 'cpu_model': info.get('cpu'), 'physical_cores': c['physical'],
                 'logical_cpus': c['logical']},
        'capture': {'start_utc': c['start'], 'end_utc': c['end'],
                    'mode': 'advanced' if c['advanced'] else 'standard'},
        'summary': {'mean_package_power_w': power, 'package_power_mean_method': method,
                    'cpu_activity_percent': cpu / (10 * c['logical'])
                    if cpu is not None and c['logical'] else None,
                    'diagnostic_status': status, 'notes': notes},
        'intervals': [
            {'index': r['index'], 'seconds': r['seconds'],
             'cpu_ms_per_s': r['cpu'],
             'cpu_activity_percent': r['cpu'] / (10 * c['logical'])
             if r['cpu'] is not None and c['logical'] and r['screen'] != 'capacity inconsistent' else None,
             'cpu_screen': r['screen'], 'mean_core_c7_percent': r['core'],
             'core_c7_overlap_lower_bound_percent': r['bound'],
             'package_residency_percent': package_residency(r, s, ventura),
             'package_power_w': s['power'] if not s['duplicate'] and s['packages'] else None,
             'duplicate': s['duplicate']}
            for r, s in zip(rows, c['samples'])],
    }

    data['signature_library'] = evaluate(data['intervals'], graphics_data(c),
        known_smc_matches(rows, info.get('version', ''),
                          c['platform'].get('Selected loaded sensor/graphics drivers', {})))
    return data


def capture_data(c):
    """Additive schema 1 fields; the original summary remains unchanged."""
    data = summary_data(c)
    data.update(workload=workload_data(rows_for(c['samples'], c['physical'], c['logical'])),
                graphics=graphics_data(c), platform=platform_data(c), interrupts=interrupt_data(c),
                battery=battery_data(c))
    return data


def structured_text(c):
    """Strict JSON; unavailable measurements stay null, not zero."""
    return json.dumps(capture_data(c), indent=2, ensure_ascii=True, allow_nan=False) + '\n'
