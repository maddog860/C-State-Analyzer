"""Optional, bounded, read-only platform observations. Never report raw registry data."""
import re
import subprocess
from collections import Counter
from platform_info import intel_macos

XCPM = ('mode','pcps_mode','vectors_loaded_count','maxbusdelay','maxintdelay',
        'mid_mode','mid_mode_active','mid_cst_control_limit','mid_applications',
        'mid_relaxations','mbd_mode','mbd_applications','mbd_relaxations',
        'deep_idle_count','cpu_thermal_level','gpu_thermal_level','io_thermal_level',
        'io_cst_control_enabled','io_epp_boost_enabled','power_source')
LATENCY = ('IOPlatformMaxBusDelay','IOPlatformMaxInterruptDelay')
PMC = ('AppleIntelPCHPMC','AppleACPIPMC')
DRIVERS = frozenset(('IOPMrootDomain','AppleACPIPCI','AppleIntelFramebuffer','AppleBacklightDisplay',
    'IODisplayWrangler','AppleIntelPCHPMC','AppleACPIPMC','X86PlatformPlugin',
    'AppleIntelMEIDriver','AppleHDAController','AppleHDADriver','AppleSMC',
    'AppleSmartBatteryManager','AppleUSBLegacyRoot','VoodooI2CPCIController',
    'VoodooI2CControllerDrive','VoodooGPIOSunrisePointLP','ApplePS2Controller',
    'IOPCIEDeviceWrapper','AppleSMBusControllerICH','AppleRTC'))
BRCM_CLASS = 'AirPort_BrcmNIC'
BRCM_DRIVER = 'com.apple.driver.AirPort.BrcmNIC'

KEXTS = ('com.apple.driver.AppleSMC','as.vit9696.VirtualSMC',
    'ru.usrsse2.SMCBatteryManager','as.lvs1974.SMCDellSensors',
    'as.vit9696.WhateverGreen','as.vit9696.SMCProcessor','ru.joedm.SMCSuperIO',
    'org.netkas.FakeSMC','org.hwsensors.driver.CPUSensors','org.hwsensors.driver.GPUSensors',
    'org.hwsensors.driver.ACPISensors','org.hwsensors.driver.LPCSensors')


def query(argv, timeout=10):
    try:
        r = subprocess.run(argv, check=True, capture_output=True, text=True,
                           errors='replace', timeout=timeout)
        return r.stdout, None
    except subprocess.TimeoutExpired:
        return '', 'timed out'
    except (OSError, subprocess.SubprocessError) as e:
        return '', type(e).__name__


def parse_xcpm(text):
    result = {}
    for key in XCPM:
        matches = re.findall(r'^machdep\.xcpm\.' + re.escape(key) + r':\s*([0-9]{1,20})[ \t]*$', text, re.M)
        if len(matches) == 1:
            result[key] = int(matches[0])
    return result


def parse_latency(text):
    result = {}
    for key in LATENCY:
        rows = re.findall(r'^.*"' + key + r'"\s*=\s*(.*)$', text, re.M)
        if len(rows) == 1:
            m = re.fullmatch(r'\(\s*(\d{1,20})\s*,\s*(\d{1,20})\s*\)\s*', rows[0])
            if m and all(int(x) <= 2**64-1 for x in m.groups()):
                result[key] = tuple(map(int, m.groups()))
    return result


def parse_powerstate(text):
    rows = Counter(); other = 0; invalid = 0
    header = re.search(r'Driver ID\s+Current State\s+Max State', text)
    if not header:
        return rows, other, invalid, False
    for line in text[header.end():].splitlines()[1:]:
        if not line.strip():
            continue
        m = re.fullmatch(r'\s*(.+?)\s+(\d+)\s+(\d+)\s+.*', line)
        if not m:
            invalid += 1; continue
        name, cur, maximum = m.group(1), int(m.group(2)), int(m.group(3))
        if cur > maximum or maximum > 255:
            invalid += 1; continue
        if name in DRIVERS:
            rows[name, cur, maximum] += 1
        else:
            other += 1
    return rows, other, invalid, True


def parse_pmc(text):
    recognized = re.findall(r'"IntelPCH"\s*=\s*(Yes|No)\s*$', text, re.M)
    states = re.findall(r'"IOPowerManagement"\s*=\s*\{([^{}]*)\}', text)
    result = {}
    if len(recognized) == 1:
        result['IntelPCH'] = recognized[0]
    if len(states) == 1:
        for k in ('CurrentPowerState','MaxPowerState','CapabilityFlags'):
            vals = re.findall(r'"'+k+r'"\s*=\s*(\d{1,20})(?=\s*[,}]|\s*$)', states[0])
            if len(vals) == 1:
                result[k] = int(vals[0])
    return result


def parse_broadcom_wifi(text):
    """Return only allowlisted AirPort_BrcmNIC identity/power properties."""
    result = {}
    ids = re.findall(r'^\s*"IONameMatched"\s*=\s*"pci([0-9a-fA-F]{4}),([0-9a-fA-F]{4})"\s*$', text, re.M)
    if len(ids) == 1 and ids[0][0].lower() == '14e4':
        result['PCIVendorID'] = ids[0][0].lower()
        result['PCIDeviceID'] = ids[0][1].lower()
    drivers = re.findall(r'^\s*"CFBundleIdentifier"\s*=\s*"([^"\r\n]{1,100})"\s*$', text, re.M)
    if drivers == [BRCM_DRIVER]:
        result['Driver'] = BRCM_DRIVER
    states = re.findall(r'"IOPowerManagement"\s*=\s*\{([^{}]*)\}', text)
    if len(states) == 1:
        for key in ('CurrentPowerState','MaxPowerState','CapabilityFlags'):
            vals = re.findall(r'"'+key+r'"\s*=\s*(\d{1,20})(?=\s*[,}]|\s*$)', states[0])
            if len(vals) == 1 and int(vals[0]) <= 2**64-1:
                result[key] = int(vals[0])
    true_power = re.findall(r'^\s*"TruePowerOff"\s*=\s*(Yes|No)\s*$', text, re.M)
    if len(true_power) == 1:
        result['TruePowerOff'] = true_power[0] == 'Yes'
    return result


def parse_kexts(text):
    result = {}
    for ident in KEXTS:
        matches = re.findall(r'(?<!\S)' + re.escape(ident) + r'\s+\(([0-9A-Za-z.\-+]{1,40})\)', text)
        if len(matches) == 1:
            result[ident] = matches[0]
    return result


def report_platform():
    observed = {}
    print('\nOptional platform diagnostics (current host, after capture):')
    print('  Snapshot only; not synchronized to the sampling intervals.')
    if not intel_macos():
        print('  Unavailable: requires Intel macOS.'); return
    def run(label, argv, parser, display, timeout=10):
        print('  ' + label + ':')
        raw, err = query(argv, timeout)
        if err:
            print('    Unavailable (' + err + ').'); return
        values = parser(raw)
        observed[label] = values
        display(values)
    def xcpm(values):
        if not values: print('    No recognized numeric fields.'); return
        for key in XCPM:
            if key in values: print(f'    {key}: {values[key]}')
        print(f'    Recognized fields: {len(values)}/{len(XCPM)}; missing fields are unknown.')
        print('    XCPM values are policy/status observations, not the hardware package limit.')
    run('XCPM', ['/usr/sbin/sysctl','machdep.xcpm'], parse_xcpm, xcpm)
    def latency(values):
        for key in LATENCY:
            if key not in values: print(f'    {key}: unavailable or ambiguous'); continue
            a,b = values[key]
            print(f'    {key}: ({a}, {b})')
            if (a,b) == (2**64-1,0): print('      No restriction indicated by this property at snapshot.')
            else: print('      Non-default tuple; investigate semantics before attribution.')
        print('    Does not measure hardware PCIe latency tolerance or firmware restrictions.')
    run('IOKit platform latency properties', ['/usr/sbin/ioreg','-l','-w0'], parse_latency, latency, 15)
    def power(data):
        rows, other, invalid, ok = data
        if not ok: print('    Unrecognized or unavailable table.'); return
        for (name,cur,maximum), n in sorted(rows.items()):
            print(f'    {name}: {cur}/{maximum} (listed rows: {n})')
        print(f'    Other rows (names omitted): {other}; unparsed/invalid rows: {invalid}')
        print('    Repeated rows are not distinct-device counts. Driver-defined states are not PCI D-states.')
    run('IOKit driver power states', ['/usr/bin/pmset','-g','powerstate'], parse_powerstate, power)
    def pmc(values):
        if not values: print('    No recognized properties.'); return
        for key,v in values.items(): print(f'    {key}: {v}')
        print('    Recognition and driver state do not establish chipset residency.')
    for cls in PMC:
        run(cls, ['/usr/sbin/ioreg','-r','-c',cls,'-d','1','-l'], parse_pmc, pmc)
    def broadcom(values):
        if not values:
            print('    No recognized Broadcom AirPort service.')
            return
        pci = ':'.join(values[k] for k in ('PCIVendorID','PCIDeviceID') if k in values)
        if pci.count(':') == 1: print('    PCI ID: ' + pci)
        if 'Driver' in values: print('    Driver: ' + values['Driver'])
        if 'CurrentPowerState' in values or 'MaxPowerState' in values:
            print(f"    Driver power state: {values.get('CurrentPowerState','?')}/{values.get('MaxPowerState','?')}")
        if 'CapabilityFlags' in values: print(f"    CapabilityFlags: {values['CapabilityFlags']}")
        if 'TruePowerOff' in values: print('    TruePowerOff: ' + ('Yes' if values['TruePowerOff'] else 'No'))
        print('    Driver state snapshot only; not watts and not synchronized to capture intervals.')
    run('Broadcom AirPort Wi-Fi', ['/usr/sbin/ioreg','-r','-c',BRCM_CLASS,'-d','1','-l'], parse_broadcom_wifi, broadcom)
    def kexts(values):
        for key,v in values.items(): print(f'    {key} ({v})')
        if not values: print('    No allowlisted identifiers matched.')
        print('    Selected loaded identifiers only; absent match is not proof of missing capability.')
        print('    Sensor drivers are potential telemetry providers, not proven package-counter sources.')
    run('Selected loaded sensor/graphics drivers', ['/usr/bin/kmutil','showloaded'], parse_kexts, kexts, 15)
    print('  No raw registry contents, arbitrary device names, or kext UUIDs included.')
    return observed
