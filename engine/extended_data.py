"""Additional filtered presentation fields; no native queries or new rules."""
from collections import defaultdict
import re
from platform_diagnostics import XCPM, LATENCY, PMC, DRIVERS, KEXTS
from pcie import KNOWN_WIFI_LABELS
from telemetry import mean_pairs
from workload import GROUPS

GROUP_LABELS = frozenset(GROUPS.values()) | {'Kernel task', 'Exited tasks (aggregate)', 'Other tasks (names omitted)'}
IRQ_LABELS = frozenset(('Ethernet controller', 'Other network controller', 'Non-volatile memory controller',
                       'Graphics controller', 'Audio controller', 'USB controller', 'Other PCIe device')) | KNOWN_WIFI_LABELS


def average(pairs):
    value, method = mean_pairs(pairs)
    return {'value': value, 'method': method, 'interval_count': len(pairs)}


def workload_data(rows):
    usable = [r for r in rows if r['tasks'] is not None]
    eligible = [r for r in usable if r['tasks']['detail_reason'] is None]
    groups = defaultdict(list)
    intervals = []
    for r in rows:
        d = r['tasks']
        kernel = d['kernel'] if d and d['kernel'] is not None and all(k <= t+.01 for k,t in zip(d['kernel'], d['total'])) else None
        detail = None
        if d and d['detail_reason'] is None:
            detail = {label: values[0] for label, values in d['groups'].items() if label in GROUP_LABELS}
            for label, cpu in detail.items():
                groups[label].append((cpu, r['seconds']))
        intervals.append({'index': r['index'], 'all_tasks_cpu_ms_per_s': d['total'][0] if d else None,
                          'interrupt_wakeups_per_s': d['total'][1] if d else None,
                          'package_idle_wakeups_per_s': d['total'][2] if d else None,
                          'kernel_cpu_ms_per_s': kernel[0] if kernel else None,
                          'other_task_cpu_ms_per_s': max(0, d['total'][0]-kernel[0]) if kernel else None,
                          'kernel_package_idle_wakeups_per_s': kernel[2] if kernel else None,
                          'group_cpu_ms_per_s': detail,
                          'detail_reason': d['detail_reason'] if d else 'task summary unavailable',
                          'rejected_detail_rows': d['rejected'] if d else None})
    metrics = ('all_tasks_cpu_ms_per_s', 'interrupt_wakeups_per_s', 'package_idle_wakeups_per_s',
               'kernel_cpu_ms_per_s', 'other_task_cpu_ms_per_s', 'kernel_package_idle_wakeups_per_s')
    return {'usable_intervals': len(usable), 'eligible_group_intervals': len(eligible),
            'intervals': intervals,
            'means': {key: average([(i[key], r['seconds']) for i,r in zip(intervals,rows) if i[key] is not None]) for key in metrics},
            'group_means_when_listed': {label: average(pairs) for label,pairs in sorted(groups.items())},
            'notes': ['Task wakeups are attribution metrics, not physical package transitions.',
                      'Group means are conditional on valid intervals where listed. Group wakeup sums are omitted.',
                      'CPU activity screening is heuristic. Other-task CPU is not user-mode CPU.']}


def platform_data(c):
    p = c['platform'] if c['advanced'] else {}
    # Decimal strings preserve exact unsigned 64-bit policy values across JSON consumers.
    xcpm = p.get('XCPM')
    latency = p.get('IOKit platform latency properties')
    states = p.get('IOKit driver power states')
    drivers = p.get('Selected loaded sensor/graphics drivers')
    broadcom = p.get('Broadcom AirPort Wi-Fi')
    def uint(v): return type(v) is int and 0 <= v < 2**64
    def pmc(label):
        d = p.get(label)
        if d is None: return None
        result = {k: str(d[k]) for k in ('CurrentPowerState','MaxPowerState','CapabilityFlags') if uint(d.get(k))}
        if d.get('IntelPCH') in ('Yes','No'): result['IntelPCH'] = d['IntelPCH']
        return result
    power_states = None
    if states is not None:
        rows, other, invalid, ok = states
        power_states = {'recognized_table': ok, 'other_rows': other, 'invalid_rows': invalid,
                        'rows': [{'driver': name, 'current': cur, 'maximum': maximum, 'listed_rows': n}
                                 for (name,cur,maximum),n in sorted(rows.items()) if name in DRIVERS]}
    broadcom_wifi = None
    if broadcom:
        pci_vendor = broadcom.get('PCIVendorID')
        pci_device = broadcom.get('PCIDeviceID')
        pci_id = None
        if isinstance(pci_vendor, str) and isinstance(pci_device, str) and re.fullmatch(r'[0-9a-f]{4}', pci_vendor) and re.fullmatch(r'[0-9a-f]{4}', pci_device):
            pci_id = pci_vendor + ':' + pci_device
        broadcom_wifi = {
            'pci_id': pci_id,
            'driver': broadcom.get('Driver') if broadcom.get('Driver') == 'com.apple.driver.AirPort.BrcmNIC' else None,
            'current_power_state': str(broadcom['CurrentPowerState']) if uint(broadcom.get('CurrentPowerState')) else None,
            'max_power_state': str(broadcom['MaxPowerState']) if uint(broadcom.get('MaxPowerState')) else None,
            'capability_flags': str(broadcom['CapabilityFlags']) if uint(broadcom.get('CapabilityFlags')) else None,
            'true_power_off': broadcom.get('TruePowerOff') if type(broadcom.get('TruePowerOff')) is bool else None,
        }
    return {'requested': c['advanced'], 'capture_synchronized': False,
            'xcpm': None if xcpm is None else {k: str(xcpm[k]) for k in XCPM if uint(xcpm.get(k))},
            'latency_properties': None if latency is None else {k: [str(v) for v in latency[k]] for k in LATENCY if k in latency and len(latency[k]) == 2 and all(uint(v) for v in latency[k])},
            'driver_power_states': power_states,
            'pmc': {label: pmc(label) for label in PMC},
            'broadcom_wifi': broadcom_wifi,
            'selected_loaded_drivers': None if drivers is None else {k: drivers[k] for k in KEXTS if k in drivers and re.fullmatch(r'[0-9A-Za-z.\-+]{1,40}', drivers[k])},
            'notes': ['Post-capture snapshot; not synchronized to sampling intervals.',
                      'Policy/status values are not hardware package limits or measured PCIe latency.',
                      'Driver states are not PCI D-states. Repeated rows are not distinct devices.',
                      'Broadcom Wi-Fi power state is a post-capture driver snapshot, not watts or interval-synchronized telemetry.']}


def interrupt_data(c):
    valid = [s for s in c['samples'] if not s['duplicate']]
    mapping = c['mapping'] if c['advanced'] else {}
    series = []
    reconciled_notes = []
    for vector,(node,label) in sorted(mapping.items()):
        if label not in IRQ_LABELS: continue
        values = [{'index': i, 'irq_per_s': s['irq'].get((vector,node)) if not s['duplicate'] else None}
                  for i,s in enumerate(c['samples'],1)]
        # Keep the legacy measured-only mean and maximum unchanged.
        pairs = [(v['irq_per_s'],s['seconds']) for v,s in zip(values,c['samples']) if v['irq_per_s'] is not None]
        reconciled = []
        if label == 'Non-volatile memory controller':
            for v,s in zip(values,c['samples']):
                if (v['irq_per_s'] is None and not s['duplicate'] and
                        (vector,node) in s.get('irq_reconciled_zero', ())):
                    v['irq_per_s'] = 0.0
                    v['provenance'] = 'summary_reconciled_zero'
                    reconciled.append(v['index'])
        if reconciled:
            reconciled_notes.append(f'NVMe vector {vector}: summary-reconciled zeros at intervals ' +
                                    ', '.join(map(str,reconciled)) + '. Means use listed measurements only.')
        if pairs:
            series.append({'vector': vector, 'label': label, 'intervals': values,
                           'mean_when_listed': average(pairs), 'max_interval_average_per_s': max(v for v,_ in pairs)})
    status = c['mapping_status']
    # Only the fixed messages emitted by the mapping routine are exported.
    if not c['advanced']: status = 'Not collected in standard mode; choose advanced diagnostics.'
    elif not re.fullmatch(r'Single MSI controller: \d+ unique vectors; \d+ ambiguous vectors excluded\.|Unsupported controller layout: \d+ base, \d+ count, \d+ name properties; expected one of each\.|Invalid controller range\.|Registry query failed: (?:OSError|ValueError|CalledProcessError|TimeoutExpired|FileNotFoundError|PermissionError|SubprocessError)', status):
        status = 'Mapping status unavailable.'
    return {'requested': c['advanced'], 'mapping_status': status, 'valid_intervals': len(valid),
            'series': series, 'notes': ['Unresolved interrupt observations are not zero.', 'Registry matches are not causal evidence.'] + reconciled_notes}


def graphics_data(c):
    return {'intervals': [{'index': i, 'gpu_active_percent': s['gpu'] if not s['duplicate'] else None,
                          'gpu_dc6_percent': s['dc6'] if not s['duplicate'] else None}
                         for i,s in enumerate(c['samples'],1)],
            'notes': ['GPU Active is not render utilization. GPU DC6 is not RC6. Values are as reported.']}


BATTERY_KEYS = ('start_utc','end_utc','capture_synchronized','telemetry_error','health_error',
                'external_power_connected','charging','voltage_v','instantaneous_current_ma',
                'average_current_ma','instantaneous_discharge_w','average_discharge_w',
                'condition','cycle_count','maximum_capacity_percent')


def battery_data(c):
    snapshot = c.get('battery')
    if snapshot is None: return None
    return {key: snapshot.get(key) for key in BATTERY_KEYS}
