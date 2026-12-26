"""Synthetic regression fixtures, with no private machine data or live commands."""
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import stat
from report import report
from report_log import save_report
from cstate_analyzer import main
from unittest.mock import patch
from telemetry import parse_samples, overlap, complete_package, mean_pairs, parse_residency
from pcie import pci_mapping, MSI, WIFI_IDS
from platform_info import physical_cores
from types import SimpleNamespace

CONTROLLER = f'"Base Vector Number" = 112\n"Vector Count" = 400\n"InterruptControllerName" = "{MSI}"\n'
DEVICE = f'''    +-o PXSX@0 <class IOPCIDevice>
        "IOInterruptControllers" = ("io-apic-0","{MSI}")
        "IOInterruptSpecifiers" = (<1200000007000000>,<0200000000000100>)
        "class-code" = <00800200>
        "vendor-id" = <86800000>
        "device-id" = <25270000>
'''
PACKAGE = 'Package 0 C-state residency: 0.00% (C2: 0.00% C3: 0.00% C6: 0.00% C7: 0.00% C8: 0.00% C9: 0.00% C10: 0.00%)\n'
POWER = 'Intel energy model derived package power (CPUs+GT+SA): 2.51W\n'
HEADER = '*** Sampled system activity (test) (10000.00ms elapsed) ***\n'
CORES = ''.join(f'Core {i} C-state residency: 95.00% (C3: 0.00% C6: 0.00% C7: 95.00%)\n' for i in range(4))

class Tests(unittest.TestCase):
    def test_overlap_and_zero(self):
        s, = parse_samples(HEADER+POWER+PACKAGE+CORES)
        self.assertTrue(complete_package(s)); self.assertAlmostEqual(overlap(s,4),79.98)
        self.assertEqual(s['seconds'],10)
    def test_headerless(self):
        s = parse_samples((POWER+PACKAGE+CORES)*2)
        self.assertEqual(len(s),2); self.assertIsNone(s[0]['seconds'])
        self.assertEqual(parse_samples('Vector 0x72(PXSX): 2.0 interrupts/sec\n'+POWER+PACKAGE)[0]['irq'],{})
    def test_inconsistent(self):
        self.assertFalse(parse_residency(95,'C7: 94.00%')['consistent'])
        self.assertTrue(parse_residency(95,'C7: 95.00%')['consistent'])
    def test_state_duplicate(self):
        self.assertFalse(parse_residency(95,'C7: 95.00% C7: 95.00%')['consistent'])
    def test_duplicate_sample(self):
        s, = parse_samples(HEADER+POWER+PACKAGE+PACKAGE+CORES)
        self.assertFalse(complete_package(s)); self.assertIsNone(overlap(s,4))
    def test_core_count(self):
        s, = parse_samples(HEADER+POWER+PACKAGE+CORES)
        self.assertIsNone(overlap(s,8))
    def test_rounding(self):
        self.assertTrue(parse_residency(95.01,'C3: 0.01% C6: 0.01% C7: 95.00%')['consistent'])
    def test_missing(self):
        s, = parse_samples(HEADER+POWER+PACKAGE.replace('C10: 0.00%','')+CORES)
        self.assertFalse(complete_package(s))
    def test_weighting(self):
        self.assertEqual(mean_pairs([(2,1),(4,3)]),(3.5,'time-weighted'))
        self.assertEqual(mean_pairs([(2,None),(4,3)])[0],3)
    def test_mapping(self):
        m,_=pci_mapping(CONTROLLER,DEVICE)
        self.assertEqual(m[0x72],('PXSX','Intel AX210/AX1675-family Wi-Fi'))
        broadcom = DEVICE.replace('<86800000>','<e4140000>').replace('<25270000>','<a0430000>')
        m,_=pci_mapping(CONTROLLER,broadcom)
        self.assertEqual(m[0x72],('PXSX','Broadcom BCM4360-family Wi-Fi'))
        for raw,label in [('<ba430000>','Broadcom BCM43602-family Wi-Fi'),('<a3430000>','Broadcom BCM4350-family Wi-Fi')]:
            variant = broadcom.replace('<a0430000>', raw)
            m,_=pci_mapping(CONTROLLER,variant)
            self.assertEqual(m[0x72],('PXSX',label))
    def test_expanded_wifi_mapping(self):
        for (vendor, device), label in WIFI_IDS.items():
            with self.subTest(vendor=hex(vendor), device=hex(device)):
                fixture = DEVICE.replace('<86800000>', '<'+vendor.to_bytes(4, 'little').hex()+'>')
                fixture = fixture.replace('<25270000>', '<'+device.to_bytes(4, 'little').hex()+'>')
                mapping, _ = pci_mapping(CONTROLLER, fixture)
                self.assertEqual(mapping[0x72], ('PXSX', label))
                self.assertTrue(label.endswith(' Wi-Fi'))
        # Independently pin the reported 8265 ID and representative new families.
        for vendor, device, label in (
            (0x8086, 0x24fd, 'Intel Wireless-AC 8265/8275-family Wi-Fi'),
            (0x8086, 0x2723, 'Intel AX200/AX1650-family Wi-Fi'),
            (0x8086, 0x095a, 'Intel Wireless 7265-family Wi-Fi'),
            (0x8086, 0x02f0, 'Intel 400-series CNVi Wi-Fi'),
            (0x14e4, 0x43b1, 'Broadcom BCM4352-family Wi-Fi'),
        ):
            self.assertEqual(WIFI_IDS[(vendor, device)], label)

    def test_wifi_class_and_vendor_guards(self):
        # Same device ID alone is not sufficient; only network class 0280
        # plus a known vendor/device pair qualifies for the Wi-Fi role.
        ac8265 = DEVICE.replace('<25270000>', '<fd240000>')
        for fixture, expected in (
            (ac8265.replace('<86800000>', '<e4140000>'), 'Other network controller'),
            (ac8265.replace('<00800200>', '<00000200>'), 'Ethernet controller'),
            (ac8265.replace('<fd240000>', '<ffff0000>'), 'Other network controller'),
            (ac8265.replace('"vendor-id" = <86800000>', ''), 'Other network controller'),
        ):
            with self.subTest(expected=expected, fixture=fixture):
                mapping, _ = pci_mapping(CONTROLLER, fixture)
                self.assertEqual(mapping[0x72], ('PXSX', expected))

    def test_ambiguity(self):
        m,status=pci_mapping(CONTROLLER,DEVICE*2)
        self.assertFalse(m); self.assertIn('1 ambiguous',status)
    def test_multi_controller(self):
        m,status=pci_mapping(CONTROLLER*2,DEVICE)
        self.assertFalse(m); self.assertIn('Unsupported controller layout',status)
    def test_invalid_msi(self):
        self.assertFalse(pci_mapping(CONTROLLER,DEVICE.replace('0200000000000100','0200000000000200'))[0])
    def test_irq(self):
        s,=parse_samples(HEADER+POWER+PACKAGE+'Vector 0x72(PXSX): 2.0 interrupts/sec\nVector 0x72(PXSX): 3.0 interrupts/sec\n')
        self.assertEqual(s['irq'][(0x72,'PXSX')],5)
    def test_topology_mock(self):
        with patch('platform_info.intel_macos',return_value=True), patch('platform_info.subprocess.run',return_value=SimpleNamespace(stdout='4\n')):
            self.assertEqual(physical_cores(),4)

    def test_report_alignment(self):
        output = StringIO()
        with redirect_stdout(output):
            report(parse_samples(HEADER+POWER+PACKAGE+CORES), {}, 'not requested', 4, 'fixture')
        lines = output.getvalue().splitlines()
        header = next(line for line in lines if line.startswith('  Core   '))
        first = next(line for line in lines if line.startswith('     0   '))
        mean = next(line for line in lines if line.startswith('  Mean   '))
        import re
        ends = [m.end() for m in re.finditer(r'C[0-9]+', header)]
        self.assertEqual(ends, [m.end() for m in re.finditer(r'[0-9.]+%', first)])
        self.assertEqual(ends, [m.end() for m in re.finditer(r'[0-9.]+%', mean)])
    def test_unique_logs_and_contents(self):
        with TemporaryDirectory() as directory:
            with patch('report_log.datetime') as dt:
                dt.now.return_value.strftime.return_value = 'fixed'
                a = save_report('one\n', directory)
                b = save_report('two\n', directory)
            self.assertNotEqual(a, b)
            self.assertEqual(a.read_text(), 'one\n')
            self.assertEqual(b.read_text(), 'two\n')
            self.assertEqual(stat.S_IMODE(a.stat().st_mode), 0o600)
    def test_cli_logging_opt_in(self):
        with TemporaryDirectory() as directory:
            source = Path(directory)/'capture.txt'
            source.write_text(HEADER+POWER+PACKAGE+CORES)
            args = ['analyzer', '--input', str(source), '--cores', '4']
            with patch('sys.argv', args), patch('cstate_analyzer.save_report') as save, redirect_stdout(StringIO()):
                self.assertEqual(main(), 0)
                save.assert_not_called()
            for flag in ('-log', '--log'):
                output = StringIO()
                with patch('sys.argv', args+[flag]), patch('cstate_analyzer.save_report', return_value=Path('sample.log')) as save, redirect_stdout(output):
                    self.assertEqual(main(), 0)
                    text, destination = save.call_args.args
                    self.assertEqual(destination, Path(__file__).resolve().parent)
                    self.assertEqual(output.getvalue(), text+'Log saved: sample.log (application directory)\n')
                    self.assertNotIn('*** Sampled', text)
            with patch('sys.argv', args+['-log']), patch('cstate_analyzer.save_report', side_effect=PermissionError(13,'Permission denied')), redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(main(), 1)
                from version import VERSION
                self.assertIn('C-State Analyzer '+VERSION, out.getvalue())
                self.assertIn('log could not be saved', err.getvalue())

if __name__=='__main__': unittest.main()
