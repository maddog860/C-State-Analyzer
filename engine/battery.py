"""Optional current-host battery snapshot, using only native registry fields."""
import plistlib
from xml.parsers.expat import ExpatError
from platform_info import intel_macos
from platform_diagnostics import query

KEYS = ('Voltage', 'InstantAmperage', 'Amperage', 'ExternalConnected', 'IsCharging')


def signed_current(value):
    """Accept signed values or unsigned 64-bit two's-complement representation."""
    if type(value) is not int or not -(2**63) <= value < 2**64:
        return None
    if value >= 2**63:
        value -= 2**64
    # Broad input guard, not an electrical specification for a laptop.
    return value if abs(value) <= 100000 else None


def parse_battery(text):
    """Reject multiple services; never combine fields across batteries."""
    try:
        roots = plistlib.loads(text.encode('utf-8'))
    except (ValueError, TypeError, OverflowError, ExpatError, plistlib.InvalidFileException):
        return {}, 'unreadable registry property list'
    if not isinstance(roots, list):
        return {}, 'unexpected registry structure'
    if len(roots) != 1 or not isinstance(roots[0], dict):
        return {}, 'expected exactly one battery service; none or multiple found'
    record = roots[0]
    fields = {}
    for key in KEYS:
        value = record.get(key)
        if key in ('ExternalConnected', 'IsCharging'):
            if type(value) is bool:
                fields[key] = value
        elif key == 'Voltage':
            if type(value) is int and 0 < value <= 100000:
                fields[key] = value
        else:
            current = signed_current(value)
            if current is not None:
                fields[key] = current
    return fields, None


def discharge_watts(fields, current_key):
    """Battery-side draw only when unambiguously unplugged and discharging."""
    v = fields.get('Voltage')
    i = fields.get(current_key)
    if (fields.get('ExternalConnected') is False and
            fields.get('IsCharging') is False and v is not None and
            i is not None and i < 0):
        return -v * i / 1000000
    return None


def report_battery():
    print('\nOptional battery telemetry (current host, after capture):')
    print('  Snapshot only; not synchronized to the sampling intervals; gauge data may lag.')
    if not intel_macos():
        print('  Unavailable: live battery collection requires Intel macOS.')
        return {'fields': {}, 'error': 'requires Intel macOS'}
    raw, error = query(['/usr/sbin/ioreg', '-a', '-r', '-c', 'AppleSmartBattery', '-d', '1', '-l'])
    if error:
        print(f'  Unavailable ({error}).')
        return {'fields': {}, 'error': error}
    fields, error = parse_battery(raw)
    if error:
        print(f'  Unavailable ({error}).')
        return {'fields': {}, 'error': error}
    external = fields.get('ExternalConnected')
    charging = fields.get('IsCharging')
    print('  External power: ' + {True: 'connected', False: 'disconnected', None: 'unknown'}[external])
    print('  Charging: ' + {True: 'yes', False: 'no', None: 'unknown'}[charging])
    v = fields.get('Voltage')
    print('  Battery voltage: ' + (f'{v/1000:.3f} V' if v is not None else 'unavailable'))
    for key, label in [('InstantAmperage', 'Instantaneous'), ('Amperage', 'Reported average')]:
        i = fields.get(key)
        print(f'  {label} current: ' + (f'{i:+d} mA' if i is not None else 'unavailable'))
        watts = discharge_watts(fields, key)
        if watts is not None:
            print(f'  {label} battery discharge power: {watts:.2f} W (voltage × current magnitude)')
    if external is True:
        print('  Whole-system draw unavailable on external power from these battery fields.')
    elif external is not False or charging is not False:
        print('  Discharge estimate unavailable: unplugged/non-charging status not established.')
    elif all(discharge_watts(fields, key) is None for key in ('InstantAmperage', 'Amperage')):
        print('  Discharge estimate unavailable: valid voltage and negative current required.')
    print(f'  Recognized fields: {len(fields)}/{len(KEYS)}; unavailable fields are not zero.')
    print('  Battery-side power includes more than CPU package power; no cross-interval subtraction.')
    print('  Only selected battery fields are reported; no raw registry data or battery identifiers.')
    return {'fields': fields, 'error': None}
