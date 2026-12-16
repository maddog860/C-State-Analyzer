"""Battery regression fixtures from observed measurements; no real registry queries."""
import unittest
from unittest.mock import patch
from pathlib import Path
from io import StringIO
from contextlib import redirect_stdout, redirect_stderr
import plistlib
from battery import parse_battery, signed_current, discharge_watts, report_battery
from cstate_analyzer import main
from test_analyzer import HEADER, POWER, PACKAGE, CORES

AC = dict(Voltage=8555, InstantAmperage=1, Amperage=1, ExternalConnected=True, IsCharging=False)
BAT = dict(Voltage=8295, InstantAmperage=18446744073709550234, Amperage=18446744073709550245, ExternalConnected=False, IsCharging=False)

def xml(*records):
    return plistlib.dumps(list(records)).decode('utf-8')

class BatteryTests(unittest.TestCase):
    def test_observed_discharge(self):
        fields, err = parse_battery(xml(BAT))
        self.assertIsNone(err)
        self.assertEqual(fields['InstantAmperage'], -1382)
        self.assertEqual(fields['Amperage'], -1371)
        self.assertAlmostEqual(discharge_watts(fields, 'InstantAmperage'), 11.46369)
        self.assertAlmostEqual(discharge_watts(fields, 'Amperage'), 11.372445)
    def test_ac_not_system_power(self):
        f, err = parse_battery(xml(AC)); self.assertIsNone(err)
        self.assertIsNone(discharge_watts(f,'Amperage'))
        f['Amperage'] = -100; self.assertIsNone(discharge_watts(f,'Amperage'))
    def test_signed_and_invalid(self):
        self.assertEqual(signed_current(-1382), -1382)
        self.assertEqual(signed_current(2**64-1), -1)
        for v in (True, '1', 1.5, 2**64, 2**32-1, -2**63-1, 100001):
            self.assertIsNone(signed_current(v))
    def test_unknown_and_conflict(self):
        for changes in ({'ExternalConnected':1}, {'IsCharging':True}, {'IsCharging':1}, {'Voltage':0}, {'InstantAmperage':4}, {'InstantAmperage':0}):
            f, _ = parse_battery(xml(dict(BAT, **changes)))
            self.assertIsNone(discharge_watts(f,'InstantAmperage'))
    def test_missing_and_multiple(self):
        self.assertEqual(parse_battery(xml({})), ({}, None))
        for source in (xml(), xml(AC,BAT), '<bad>', plistlib.dumps(AC).decode()):
            f, err = parse_battery(source); self.assertEqual(f,{}); self.assertIsNotNone(err)
    def test_report_and_privacy(self):
        fixture = dict(BAT, SerialNumber='PRIVATE', Other='PRIVATE')
        with patch('battery.intel_macos',return_value=True), patch('battery.query',return_value=(xml(fixture),None)) as q, redirect_stdout(StringIO()) as out:
            report_battery()
        self.assertEqual(q.call_count,1)
        s=out.getvalue(); self.assertIn('11.46 W',s); self.assertIn('11.37 W',s); self.assertNotIn('PRIVATE',s)
        self.assertIn('not synchronized',s)
    def test_unavailable(self):
        with patch('battery.intel_macos',return_value=False), patch('battery.query') as q, redirect_stdout(StringIO()) as out:
            report_battery(); q.assert_not_called(); self.assertIn('Unavailable',out.getvalue())
        with patch('battery.intel_macos',return_value=True), patch('battery.query',return_value=('', 'timed out')), redirect_stdout(StringIO()) as out:
            report_battery(); self.assertIn('timed out',out.getvalue())
    def test_opt_in_and_log(self):
        for enabled in (False,True):
            args=['analyzer','--cores','4','-log']+(['--sensors'] if enabled else [])
            with patch('sys.argv',args), patch('sys.stdin',StringIO(HEADER+POWER+PACKAGE+CORES)), patch('battery.report_battery',side_effect=lambda:print('BATTERY TEST MARKER')) as diagnostic, patch('cstate_analyzer.save_report',return_value=Path('test.log')) as save, redirect_stdout(StringIO()) as out:
                self.assertEqual(main(),0)
                self.assertEqual(diagnostic.call_count,int(enabled))
                self.assertEqual('BATTERY TEST MARKER' in save.call_args.args[0],enabled)
                self.assertEqual(out.getvalue(),save.call_args.args[0]+'Log saved: test.log (application directory)\n')
    def test_offline_rejected(self):
        with patch('sys.argv',['analyzer','--input','test.txt','--sensors']), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as err: main()
            self.assertEqual(err.exception.code,2)

if __name__ == '__main__': unittest.main()
