"""Presentation extension regressions; all native queries are mocked."""
import copy
import json
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from test_interactive import session, CAPTURE, HEALTHY, HEADER, POWER, PACKAGE, CORES
from test_workload import NORMAL_TABLE, TABLE
from test_battery import BAT, AC, xml
from session_data import capture_data, structured_text, summary_data
from interactive import run_menu, full_detail
from battery_health import show_battery


class ExtendedTests(unittest.TestCase):
    def test_workload_values_match_text(self):
        c = session(CAPTURE * 2)
        c['samples'][0]['seconds'] = 10; c['samples'][1]['seconds'] = 20
        c['samples'][1]['task_sections'][0] = [line.replace('200.00 200.00','300.00 300.00') for line in c['samples'][1]['task_sections'][0]]
        d = capture_data(c)['workload']
        self.assertEqual(d['usable_intervals'], 2)
        self.assertEqual(d['eligible_group_intervals'], 2)
        self.assertAlmostEqual(d['means']['all_tasks_cpu_ms_per_s']['value'], 800/3)
        self.assertEqual(d['means']['kernel_cpu_ms_per_s']['value'], 50)
        self.assertEqual(d['means']['package_idle_wakeups_per_s']['value'], 83)
        self.assertEqual(d['group_means_when_listed']['Spotlight indexing']['value'], 120)
        with redirect_stdout(StringIO()) as out: full_detail(c)
        self.assertIn('Mean ALL_TASKS CPU: 266.67 ms/s (time-weighted)',out.getvalue())
        self.assertIn('Kernel task CPU: 50.00 ms/s',out.getvalue())
        self.assertIn('120.00',out.getvalue())

    def test_missing_duplicate_and_old_task_layout(self):
        c = session(CAPTURE + CAPTURE.replace(NORMAL_TABLE,TABLE) + HEADER+POWER+PACKAGE+CORES)
        c['samples'][0]['duplicate'] = True
        d = capture_data(c)['workload']
        self.assertEqual(d['usable_intervals'],1)
        self.assertEqual(d['eligible_group_intervals'],0)
        self.assertIsNone(d['intervals'][0]['all_tasks_cpu_ms_per_s'])
        self.assertEqual(d['intervals'][1]['all_tasks_cpu_ms_per_s'],200)
        self.assertIsNone(d['intervals'][1]['group_cpu_ms_per_s'])
        self.assertIsNone(d['intervals'][2]['all_tasks_cpu_ms_per_s'])
        self.assertEqual(d['group_means_when_listed'],{})

    def test_advanced_allowlists_and_uint64(self):
        c = session(CAPTURE * 2); c['advanced'] = True
        c['mapping'] = {112:('PRIVATE_NODE','Graphics controller'), 113:('PRIVATE_NODE','PRIVATE_LABEL'), 114:('WIFI_NODE','Broadcom BCM4360-family Wi-Fi')}
        c['mapping_status'] = 'Single MSI controller: 3 unique vectors; 0 ambiguous vectors excluded.'
        c['samples'][0]['irq'] = {(112,'PRIVATE_NODE'):10, (113,'PRIVATE_NODE'):99, (114,'WIFI_NODE'):4}
        c['samples'][1]['irq'] = {(112,'OTHER_NODE'):20}
        c['samples'][0]['gpu'] = 100.02; c['samples'][0]['dc6'] = 0.
        c['platform'] = {'XCPM': {'maxbusdelay': 2**32-1, 'PRIVATE_KEY': 7},
            'IOKit platform latency properties': {'IOPlatformMaxBusDelay': (2**64-1,0)},
            'IOKit driver power states': (Counter({('AppleSMC',1,1):2,('PRIVATE_DRIVER',1,1):1}),1,0,True),
            'AppleIntelPCHPMC': {'IntelPCH':'Yes','CurrentPowerState':1,'PRIVATE_KEY':9},
            'Broadcom AirPort Wi-Fi': {'PCIVendorID':'14e4','PCIDeviceID':'43a0','Driver':'com.apple.driver.AirPort.BrcmNIC','CurrentPowerState':2,'MaxPowerState':2,'CapabilityFlags':61440,'TruePowerOff':True,'PRIVATE_KEY':9},
            'Selected loaded sensor/graphics drivers': {'as.vit9696.VirtualSMC':'1.3.6','PRIVATE_KEXT':'1'}}
        before = copy.deepcopy(c)
        with patch('subprocess.run',side_effect=AssertionError('unexpected query')):
            text=structured_text(c)
        self.assertEqual(c,before)
        self.assertNotIn('PRIVATE_',text); self.assertNotIn('PrivateApplication',text)
        d=json.loads(text)
        self.assertEqual(d['platform']['latency_properties']['IOPlatformMaxBusDelay'],['18446744073709551615','0'])
        self.assertEqual(d['platform']['xcpm']['maxbusdelay'],'4294967295')
        self.assertIsNone(d['platform']['pmc']['AppleACPIPMC'])
        self.assertEqual(d['platform']['driver_power_states']['rows'][0]['listed_rows'],2)
        self.assertEqual(d['platform']['broadcom_wifi'], {'pci_id':'14e4:43a0','driver':'com.apple.driver.AirPort.BrcmNIC','current_power_state':'2','max_power_state':'2','capability_flags':'61440','true_power_off':True})
        self.assertEqual(d['interrupts']['series'][0]['intervals'][1]['irq_per_s'],None)
        self.assertEqual(d['interrupts']['series'][0]['mean_when_listed']['value'],10)
        wifi = next(x for x in d['interrupts']['series'] if x['label'] == 'Broadcom BCM4360-family Wi-Fi')
        self.assertEqual(wifi['mean_when_listed']['value'],4)
        self.assertEqual(d['graphics']['intervals'][0]['gpu_active_percent'],100.02)
        self.assertEqual(d['graphics']['intervals'][0]['gpu_dc6_percent'],0.)
        self.assertIsNone(d['graphics']['intervals'][1]['gpu_active_percent'])

    def test_8265_capture_preserves_measured_values_and_missing_intervals(self):
        from pcie import pci_mapping
        from test_analyzer import CONTROLLER, DEVICE
        c = session(CAPTURE * 3)
        c['advanced'] = True
        fixture = DEVICE.replace('<25270000>', '<fd240000>').replace('PXSX', 'PRIVATE_NODE')
        c['mapping'], c['mapping_status'] = pci_mapping(CONTROLLER, fixture)
        c['samples'][0]['irq'] = {(0x72, 'PRIVATE_NODE'): 12.5}
        c['samples'][1]['irq'] = {(0x72, 'PRIVATE_NODE'): 0.0}
        c['samples'][2]['irq'] = {(0x72, 'OTHER_NODE'): 99.0}
        for sample in c['samples']:
            sample['seconds'] = 10
        # Compare against the same observations as an unmapped generic network
        # controller: only the label should change, never the numbers.
        generic = copy.deepcopy(c)
        generic['mapping'][0x72] = ('PRIVATE_NODE', 'Other network controller')
        baseline = capture_data(generic)
        text = structured_text(c)
        self.assertNotIn('PRIVATE_NODE', text)
        result = json.loads(text)
        self.assertEqual(result['interrupts']['series'][0]['label'],
                         'Intel Wireless-AC 8265/8275-family Wi-Fi')
        series = result['interrupts']['series'][0]
        self.assertEqual([i['irq_per_s'] for i in series['intervals']], [12.5, 0.0, None])
        self.assertEqual(series['mean_when_listed']['value'], 6.25)
        baseline['interrupts']['series'][0]['label'] = series['label']
        self.assertEqual(result, baseline)

    def test_standard_fields_and_summary_unchanged(self):
        for c in (session(),session(HEALTHY*2),session(HEADER+POWER+PACKAGE+CORES)):
            d = capture_data(c)
            self.assertEqual({k:d[k] for k in summary_data(c)},summary_data(c))
            self.assertFalse(d['platform']['requested']); self.assertIsNone(d['platform']['xcpm'])
            self.assertFalse(d['interrupts']['requested']); self.assertEqual(d['interrupts']['series'],[])
            self.assertIsNone(d['battery'])

    def test_battery_snapshot_ac_discharge_and_failure(self):
        for record, expected in ((AC,None),(BAT,11.46369)):
            with patch('battery.intel_macos',return_value=True),patch('battery.query',return_value=(xml(dict(record,SerialNumber='PRIVATE')),None)) as q,patch('battery_health.query',return_value=('Condition: Normal\nCycle Count: 123\nMaximum Capacity: 89%\nSerial Number: PRIVATE',None)) as h,redirect_stdout(StringIO()):
                snap=show_battery()
            q.assert_called_once(); h.assert_called_once()
            self.assertEqual(snap['instantaneous_discharge_w'],expected)
            self.assertEqual(snap['cycle_count'],123); self.assertFalse(snap['capture_synchronized'])
            c=session(); c['battery']=dict(snap,serial='PRIVATE')
            self.assertNotIn('PRIVATE',structured_text(c))
        with patch('battery.intel_macos',return_value=True),patch('battery.query',return_value=('', 'timed out')),patch('battery_health.query',return_value=('', 'timed out')),redirect_stdout(StringIO()):
            snap=show_battery()
        self.assertEqual(snap['telemetry_error'],'timed out'); self.assertEqual(snap['health_error'],'timed out')
        self.assertIsNone(snap['voltage_v']); self.assertIsNone(snap['cycle_count'])

    def test_menu_snapshot_retained_on_failure_cleared_on_success(self):
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',side_effect=[session(),ValueError('bad'),session()]) as cap,patch('battery_health.show_battery',return_value={'cycle_count':123}) as bat,patch('builtins.input',side_effect=['j','4','j','7','j','7','j','q']),patch('interactive.save_structured',return_value=Path('test.json')) as save:
            self.assertEqual(run_menu(),0)
        self.assertEqual(cap.call_count,3); bat.assert_called_once()
        snapshots=[json.loads(call.args[0])['battery'] for call in save.call_args_list]
        self.assertIsNone(snapshots[0]); self.assertEqual(snapshots[1]['cycle_count'],123)
        self.assertEqual(snapshots[2],snapshots[1]); self.assertIsNone(snapshots[3])
