"""Synthetic and mocked platform tests; no live system queries."""
import unittest
from unittest.mock import patch
from io import StringIO
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
from platform_diagnostics import (parse_xcpm, parse_latency, parse_powerstate,
    parse_pmc, parse_broadcom_wifi, parse_kexts, report_platform, query)
from cstate_analyzer import main
from test_analyzer import HEADER, POWER, PACKAGE, CORES

X = 'machdep.xcpm.mode: 1\nmachdep.xcpm.maxbusdelay: 4294967295\nmachdep.xcpm.mid_mode_active: 0\n'
L = '  "IOPlatformMaxBusDelay" = (18446744073709551615,0)\n  "IOPlatformMaxInterruptDelay" = (18446744073709551615,0)\n'
P = '  Driver ID  Current State  Max State  Current State Description\nAppleIntelFramebuffer 2 2 USEABLE\nAppleIntelFramebuffer 2 2 USEABLE\nPrivateDeviceName 2 2 USEABLE\nAppleRTC 3 2 None\n'
M = ' "IntelPCH" = Yes\n "IOPowerManagement" = {"CapabilityFlags"=32768,"MaxPowerState"=1,"CurrentPowerState"=1}\n'
K = ' 1 0 address size wired as.vit9696.VirtualSMC (1.3.6) PRIVATE-UUID\n 2 0 address size wired as.vit9696.SMCProcessor (1.3.6) PRIVATE-UUID\n'
B = ' \"IONameMatched\" = \"pci14e4,43a0\"\n \"IOPowerManagement\" = {\"CapabilityFlags\"=61440,\"MaxPowerState\"=2,\"CurrentPowerState\"=2}\n \"TruePowerOff\" = Yes\n \"CFBundleIdentifier\" = \"com.apple.driver.AirPort.BrcmNIC\"\n'

class PlatformTests(unittest.TestCase):
    def test_xcpm(self):
        self.assertEqual(parse_xcpm(X)['mode'],1)
        self.assertNotIn('mode',parse_xcpm(X+'machdep.xcpm.mode: 0\n'))
        self.assertNotIn('unknown',parse_xcpm('machdep.xcpm.unknown: 123'))
    def test_latency(self):
        self.assertEqual(parse_latency(L)['IOPlatformMaxBusDelay'],(2**64-1,0))
        self.assertEqual(parse_latency(L+L),{})
        self.assertEqual(parse_latency('"IOPlatformMaxBusDelay" = (18446744073709551616,0)'),{})
    def test_powerstate(self):
        rows,other,invalid,ok = parse_powerstate(P)
        self.assertTrue(ok); self.assertEqual(rows[('AppleIntelFramebuffer',2,2)],2)
        self.assertEqual((other,invalid),(1,1)); self.assertFalse(parse_powerstate('unavailable')[3])
    def test_pmc(self):
        self.assertEqual(parse_pmc(M), {'IntelPCH':'Yes','CurrentPowerState':1,'MaxPowerState':1,'CapabilityFlags':32768})
        self.assertEqual(parse_pmc(M+M),{})
    def test_broadcom_wifi(self):
        self.assertEqual(parse_broadcom_wifi(B), {
            'PCIVendorID':'14e4','PCIDeviceID':'43a0','Driver':'com.apple.driver.AirPort.BrcmNIC',
            'CurrentPowerState':2,'MaxPowerState':2,'CapabilityFlags':61440,'TruePowerOff':True})
        ambiguous = parse_broadcom_wifi(B + ' \"IOPowerManagement\" = {\"MaxPowerState\"=9,\"CurrentPowerState\"=9}\n')
        self.assertNotIn('CurrentPowerState', ambiguous); self.assertEqual(ambiguous['PCIDeviceID'],'43a0')
        self.assertEqual(parse_broadcom_wifi(B.replace('pci14e4,43a0','pci8086,2725')).get('PCIVendorID'),None)

    def test_kexts(self):
        self.assertEqual(parse_kexts(K),{'as.vit9696.VirtualSMC':'1.3.6','as.vit9696.SMCProcessor':'1.3.6'})
        self.assertEqual(parse_kexts(K+K),{})
    def test_timeout(self):
        with patch('platform_diagnostics.subprocess.run', side_effect=subprocess.TimeoutExpired('test',1)):
            self.assertEqual(query(['test']),('', 'timed out'))
    def test_unsupported_host(self):
        with patch('platform_diagnostics.intel_macos',return_value=False), patch('platform_diagnostics.query') as q, redirect_stdout(StringIO()) as out:
            report_platform(); q.assert_not_called(); self.assertIn('requires Intel macOS',out.getvalue())
    def test_report_privacy(self):
        with patch('platform_diagnostics.intel_macos',return_value=True), patch('platform_diagnostics.query',side_effect=[(X,None),(L,None),(P,None),(M,None),(M,None),(B,None),(K,None)]) as q, redirect_stdout(StringIO()) as out:
            report_platform()
        s=out.getvalue(); self.assertEqual(q.call_count,7)
        self.assertIn('AppleIntelFramebuffer: 2/2 (listed rows: 2)',s)
        self.assertIn('as.vit9696.VirtualSMC (1.3.6)',s)
        self.assertIn('PCI ID: 14e4:43a0',s); self.assertIn('Driver power state: 2/2',s)
        self.assertNotIn('PrivateDeviceName',s); self.assertNotIn('PRIVATE-UUID',s)
        self.assertIn('Snapshot only',s)
    def test_partial_failure(self):
        with patch('platform_diagnostics.intel_macos',return_value=True), patch('platform_diagnostics.query',side_effect=[('', 'timed out'),(L,None),(P,None),(M,None),(M,None),(B,None),(K,None)]), redirect_stdout(StringIO()) as out:
            report_platform()
        self.assertIn('Unavailable (timed out)',out.getvalue()); self.assertIn('SMCProcessor',out.getvalue())
    def test_opt_in_and_log(self):
        for enabled in (False,True):
            args=['analyzer','--cores','4','-log']+(['--platform'] if enabled else [])
            def marker(): print('PLATFORM TEST MARKER')
            with patch('sys.argv',args), patch('sys.stdin',StringIO(HEADER+POWER+PACKAGE+CORES)), patch('platform_diagnostics.report_platform',side_effect=marker) as diagnostic, patch('cstate_analyzer.save_report',return_value=Path('test.log')) as save, redirect_stdout(StringIO()) as out:
                self.assertEqual(main(),0)
                self.assertEqual(diagnostic.call_count,int(enabled))
                self.assertEqual('PLATFORM TEST MARKER' in save.call_args.args[0],enabled)
                self.assertEqual(out.getvalue(),save.call_args.args[0]+'Log saved: test.log (application directory)\n')
    def test_offline_rejected(self):
        with patch('sys.argv',['analyzer','--input','test.txt','--platform']), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as err: main()
            self.assertEqual(err.exception.code,2)

if __name__ == '__main__': unittest.main()
