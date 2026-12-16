"""On-demand battery information; no full profiler output or identifiers displayed."""
import re
from datetime import datetime, timezone
from battery import discharge_watts
from battery import report_battery
from platform_diagnostics import query


def health_fields(text):
    fields={}
    for key,pat in [('condition',r'^\s*Condition:\s*(Normal|Service Recommended|Replace Soon|Replace Now|Service Battery)\s*$'),('cycles',r'^\s*Cycle Count:\s*(\d{1,6})\s*$'),('capacity',r'^\s*Maximum Capacity:\s*(\d{1,3})%\s*$')]:
        m=re.findall(pat,text,re.M)
        if len(m)==1 and (key!='capacity' or 0<=int(m[0])<=100): fields[key]=m[0]
    return fields


def show_battery():
    start = datetime.now(timezone.utc).isoformat(timespec='seconds')
    telemetry = report_battery()
    fields = telemetry['fields']
    print('\nBattery health (current system report, not capture-synchronized):')
    raw,error=query(['/usr/sbin/system_profiler','SPPowerDataType'],20)
    f = health_fields(raw) if not error else {}
    if error: print('  Health information unavailable ('+error+').')
    else:
        print('  Condition: '+f.get('condition','unavailable'))
        print('  Cycle count: '+f.get('cycles','unavailable'))
        print('  Maximum capacity: '+(f['capacity']+'%' if 'capacity' in f else 'unavailable'))
        if f.get('condition')=='Normal': print('  Healthy as reported by macOS; not a battery stress test.')
        elif 'condition' in f: print('  Warning: macOS reports a service condition. Battery health can affect runtime; this does not establish a package idle restriction.')
        else: print('  Health indeterminate; no recognized condition.')
        print('  Battery discharge reflects whole-system use; charging or a worn battery alone does not prove a CPU C-state problem.')
    return {'start_utc': start, 'end_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'capture_synchronized': False, 'telemetry_error': telemetry['error'], 'health_error': error,
            'external_power_connected': fields.get('ExternalConnected'), 'charging': fields.get('IsCharging'),
            'voltage_v': fields['Voltage']/1000 if 'Voltage' in fields else None,
            'instantaneous_current_ma': fields.get('InstantAmperage'), 'average_current_ma': fields.get('Amperage'),
            'instantaneous_discharge_w': discharge_watts(fields,'InstantAmperage'),
            'average_discharge_w': discharge_watts(fields,'Amperage'),
            'condition': f.get('condition'), 'cycle_count': int(f['cycles']) if 'cycles' in f else None,
            'maximum_capacity_percent': int(f['capacity']) if 'capacity' in f else None}
