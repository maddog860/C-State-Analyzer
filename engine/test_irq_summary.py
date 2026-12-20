"""Synthetic fixtures mirror the observed six-interval Intel text layout."""
import unittest
from telemetry import parse_samples, reconcile_nvme_zeros, _rounded_irq_count
from extended_data import interrupt_data
from test_interactive import CAPTURE
import re
import json
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
import gui_capture as gui

KEY = (113, 'NVME')
MAP = {113: ('NVME', 'Non-volatile memory controller')}
RATES = ['25.40', '9.00', '2.00', '10.80', '1.60', None]
DURATIONS = ['10000.59','10001.37','10001.36','10001.38','10001.43','10000.92']

def table(rate, node='NVME'):
    row = '' if rate is None else f'\tVector 0x71({node}): {rate} interrupts/sec\n'
    return '****  Interrupt distribution ****\n\nCPU 0:\n' + row + '\tVector 0xdd(TMR): 10.00 interrupts/sec\nCPU 1:\n\tVector 0xdd(TMR): 5.00 interrupts/sec\n'

def fixture(rates=RATES, total='8.13', summary_ms='60007.15'):
    blocks = []
    for rate, duration in zip(rates,DURATIONS):
        blocks.append(f'*** Sampled system activity (fixture) ({duration}ms elapsed) ***\n' + table(rate))
    return '\n'.join(blocks) + f'\n*** Summary system activity (fixture) ({summary_ms}ms elapsed) ***\n' + table(total)

def resolve(raw, mapping=MAP, expected=6, logical=2, mutate=lambda s: None):
    samples = parse_samples(raw)
    mutate(samples)
    reconcile_nvme_zeros(raw,samples,mapping,expected,logical)
    return samples

def marked(samples):
    return [i for i,s in enumerate(samples,1) if KEY in s.get('irq_reconciled_zero',())]

class IRQSummaryTests(unittest.TestCase):
    def test_real_layout_and_reported_mean(self):
        raw = fixture()
        samples = resolve(raw)
        self.assertEqual(len(samples),6)
        self.assertEqual(marked(samples),[6])
        self.assertNotIn(KEY,samples[-1]['irq'])
        data = interrupt_data({'samples':samples,'mapping':MAP,'advanced':True,'mapping_status':'Invalid controller range.'})
        series = data['series'][0]
        self.assertEqual(series['intervals'][-1],{'index':6,'irq_per_s':0.,'provenance':'summary_reconciled_zero'})
        self.assertEqual(series['mean_when_listed']['interval_count'],5)
        self.assertAlmostEqual(series['mean_when_listed']['value'],9.759748014893376)
        self.assertEqual(series['max_interval_average_per_s'],25.4)
        self.assertIn('intervals 6',data['notes'][-1])

    def test_unaccounted_interrupts_do_not_fill(self):
        self.assertEqual(marked(resolve(fixture(total='8.15'))),[])

    def test_multiple_missing_intervals(self):
        self.assertEqual(marked(resolve(fixture(rates=['25.40','9.00',None,'10.80','1.60',None],total='7.80'))),[3,6])

    def test_invalid_context_fails_closed(self):
        raw=fixture()
        for data in [
            raw.split('\n*** Summary system activity')[0],
            fixture(summary_ms='61007.15'),
            fixture(total=None),
            raw.replace('CPU 1:', 'CPU 2:',1),
            raw.replace('interrupts/sec','???',1),
            raw.replace('0x71(NVME)', '0x71(OTHER)',1),
            raw.replace('****  Interrupt distribution ****','****  Other ****',1),
            raw.replace('CPU 0:\n','CPU 0:\nCPU 0:\n',1),
            raw.replace('25.40','25.4',1),
            fixture(rates=[None]*6,total='0.00'),
            raw+'\n*** Summary system activity (fixture) (60007.15ms elapsed) ***\n'+table('8.13'),
        ]:
            with self.subTest(data=data[:120]):
                self.assertEqual(marked(resolve(data)),[])
        self.assertEqual(marked(resolve(raw,logical=3)),[])
        self.assertEqual(marked(resolve(raw,expected=3)),[])
        self.assertEqual(marked(resolve(raw,mapping={113:('NVME','Graphics controller')})),[])
        self.assertEqual(marked(resolve(raw,mutate=lambda s:s[0].update(duplicate=True))),[])
        self.assertEqual(marked(resolve(raw,mutate=lambda s:s[0]['irq'].update({KEY:999.}))),[])

    def test_rounding_must_be_unambiguous(self):
        self.assertEqual(_rounded_irq_count('8.13','60007.15'),488)
        self.assertIsNone(_rounded_irq_count('8.13','180000.00'))
        self.assertIsNone(_rounded_irq_count('8.130','60007.15'))

    def test_gui_one_sampler_and_export(self):
        raw = fixture()
        payload = CAPTURE.split('\n',1)[1]
        raw = re.sub(r'(\*\*\* Sampled system activity[^\n]*\n)',
                     lambda m: m[1]+payload,raw)
        with patch('gui_capture.intel_macos',return_value=True), \
             patch('gui_capture.os.geteuid',return_value=501), \
             patch('gui_capture.sys.argv',['gui_capture.py','advanced']), \
             patch('interactive.host_info',return_value={}), \
             patch('interactive.physical_cores',return_value=1), \
             patch('interactive.logical_cpus',return_value=2), \
             patch('gui_capture.native_sample',return_value=(raw,'2026-01-01T00:00:00Z','2026-01-01T00:01:00Z')) as sampler, \
             patch('interactive.read_ioreg',return_value=''), \
             patch('interactive.pci_mapping',return_value=(MAP,'Single MSI controller: 1 unique vectors; 0 ambiguous vectors excluded.')), \
             patch('interactive.report_platform',return_value={}), \
             redirect_stdout(StringIO()) as out:
            self.assertEqual(gui.main(),0)
        sampler.assert_called_once_with(gui.ADVANCED)
        self.assertIn('--show-usage-summary',gui.ADVANCED)
        self.assertNotIn('--show-usage-summary',gui.STANDARD)
        data=json.loads(out.getvalue())
        self.assertEqual(len(data['intervals']),6)
        self.assertEqual(data['interrupts']['series'][0]['intervals'][-1],
                         {'index':6,'irq_per_s':0.,'provenance':'summary_reconciled_zero'})
        trace=data['nvme_trace'][-1]
        self.assertEqual(trace['raw_vector_rows'],0)
        self.assertIsNone(trace['parsed_rate'])
        self.assertEqual(trace['exported_rate'],0.)
        self.assertNotIn('PrivateApplication',out.getvalue())

    def test_summary_does_not_duplicate_last_sample(self):
        raw = CAPTURE * 6
        summary = re.sub(r'(?m)^\*\*\* Sampled system activity', '*** Summary system activity', CAPTURE, count=1)
        self.assertEqual(parse_samples(raw+'\n'+summary),parse_samples(raw))

if __name__ == '__main__':
    unittest.main()
