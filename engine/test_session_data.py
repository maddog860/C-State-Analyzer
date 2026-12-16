"""GUI foundation regressions: same capture, same analysis, filtered output."""
import copy
import json
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from interactive import summary, run_menu
from report_log import save_structured, save_report
from session_data import summary_data, structured_text, capture_data
from signatures import rows_for, assess
from telemetry import mean_pairs
from test_interactive import session, CAPTURE, HEALTHY, HEADER, POWER, PACKAGE, CORES


class SessionDataTests(unittest.TestCase):
    def test_summary_matches_existing_calculations_and_terminal(self):
        for text in (CAPTURE, CAPTURE * 2, HEALTHY * 2, HEALTHY + CAPTURE,
                     HEADER + POWER + PACKAGE + CORES):
            with self.subTest(text_length=len(text)):
                c = session(text)
                d = json.loads(structured_text(c))
                rows = rows_for(c['samples'], c['physical'], c['logical'])
                status, notes = assess(rows, c['info']['version'], {})
                self.assertEqual(d['summary']['diagnostic_status'], status)
                self.assertEqual(d['summary']['notes'], notes)
                p, method = mean_pairs([(s['power'], s['seconds']) for s in c['samples']
                                         if not s['duplicate'] and s['packages'] and s['power'] is not None])
                self.assertEqual(d['summary']['mean_package_power_w'], p)
                self.assertEqual(d['summary']['package_power_mean_method'], method)
                cpu, _ = mean_pairs([(r['cpu'], r['seconds']) for r in rows if r['cpu'] is not None and r['screen'] != 'capacity inconsistent'])
                self.assertEqual(d['summary']['cpu_activity_percent'], None if cpu is None else cpu / 80)
                with redirect_stdout(StringIO()) as out:
                    self.assertEqual(summary(c), status)
                self.assertIn('Diagnostic status: ' + status, out.getvalue())
                if p is not None: self.assertIn(f'{p:.2f} W ({method})', out.getvalue())
                for r, item in zip(rows, d['intervals']):
                    self.assertEqual(item['mean_core_c7_percent'], r['core'])
                    self.assertEqual(item['core_c7_overlap_lower_bound_percent'], r['bound'])
                    self.assertEqual(item['cpu_ms_per_s'], r['cpu'])
                    self.assertEqual(item['package_residency_percent'], {f'c{k}': None if r['pkg'] is None else r['pkg'].get(k) for k in (2,3,6,7,8,9,10)})

    def test_null_distinct_from_zero_and_duplicate(self):
        c = session(HEADER + POWER + PACKAGE + CORES)
        d = summary_data(c)['intervals'][0]
        self.assertIsNone(d['cpu_activity_percent'])
        self.assertEqual(d['package_residency_percent']['c6'], 0.0)
        c['samples'][0]['duplicate'] = True
        d = summary_data(c)['intervals'][0]
        self.assertTrue(d['duplicate'])
        self.assertIsNone(d['package_residency_percent']['c6'])
        self.assertIsNone(d['package_power_w'])
        self.assertIsNone(d['mean_core_c7_percent'])

    def test_ventura_exports_partial_package_states_only_on_ventura(self):
        partial = PACKAGE.replace(' C8: 0.00% C9: 0.00% C10: 0.00%', '')
        text = HEADER + POWER + partial + CORES
        c = session(text)
        c['info']['version'] = '13.7.1'
        d = summary_data(c)['intervals'][0]
        self.assertEqual(d['package_residency_percent']['c6'], 0.0)
        self.assertIsNone(d['package_residency_percent']['c8'])
        self.assertIsNone(d['package_residency_percent']['c10'])
        for version in ('14.5', '15.7.9'):
            c2 = session(text)
            c2['info']['version'] = version
            d2 = summary_data(c2)['intervals'][0]
            self.assertIsNone(d2['package_residency_percent']['c6'])
            self.assertTrue(all(v is None for v in d2['package_residency_percent'].values()))

    def test_no_topology(self):
        c = session(); c['physical'] = None; c['logical'] = None
        d = summary_data(c)
        self.assertIsNone(d['summary']['cpu_activity_percent'])
        self.assertIsNone(d['intervals'][0]['mean_core_c7_percent'])
        self.assertIsNotNone(d['intervals'][0]['cpu_ms_per_s'])

    def test_capacity_inconsistent(self):
        c = session(); c['logical'] = 0
        self.assertIsNone(summary_data(c)['summary']['cpu_activity_percent'])
        # Retain a measured CPU rate even when topology makes normalization invalid.
        c['logical'] = 1
        with patch('session_data.rows_for', return_value=[dict(index=1,seconds=10,core=80,bound=20,pkg=None,cpu=2000,screen='capacity inconsistent',tasks=None)]):
            d = summary_data(c)
        self.assertIsNone(d['summary']['cpu_activity_percent'])
        self.assertIsNone(d['intervals'][0]['cpu_activity_percent'])
        self.assertEqual(d['intervals'][0]['cpu_ms_per_s'], 2000)

    def test_privacy_and_no_mutation(self):
        c = session(); c['info']['serial'] = 'SECRET_SERIAL'
        c['platform']['unapproved'] = 'SECRET_PLATFORM'
        c['mapping'][1] = ('SECRET_DEVICE','SECRET_DEVICE')
        c['platform_text'] = 'SECRET_REGISTRY'
        before = copy.deepcopy(c)
        text = structured_text(c)
        self.assertEqual(c, before)
        for secret in ('PrivateApplication','DEAD_TASKS','SECRET_','local_rows','task_sections','platform_text'):
            self.assertNotIn(secret, text)
        self.assertEqual(json.loads(text)['schema_version'],1)

    def test_time_weighting(self):
        c = session(CAPTURE * 2)
        c['samples'][0]['seconds'] = 10; c['samples'][1]['seconds'] = 20
        c['samples'][0]['power'] = 1; c['samples'][1]['power'] = 4
        self.assertEqual(summary_data(c)['summary']['mean_package_power_w'],3)
        c['samples'][1]['seconds'] = None
        self.assertEqual(summary_data(c)['summary']['mean_package_power_w'],2.5)
        self.assertIn('unweighted',summary_data(c)['summary']['package_power_mean_method'])

    def test_file_permissions_and_unique_names(self):
        with tempfile.TemporaryDirectory() as directory:
            text = structured_text(session())
            first = save_structured(text, directory)
            second = save_structured(text, directory)
            log = save_report('old-style text',directory)
            self.assertNotEqual(first,second)
            self.assertTrue(first.name.startswith('cstate_data_'))
            self.assertEqual(first.suffix,'.json')
            self.assertEqual(first.read_text(),text)
            self.assertEqual(stat.S_IMODE(first.stat().st_mode),0o600)
            self.assertTrue(log.name.startswith('cstate_report_'))
            self.assertEqual(log.suffix,'.log')

    def test_menu_export_without_new_capture_or_summary(self):
        c = session()
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',return_value=c) as capture_mock,patch('builtins.input',side_effect=['j','q']),patch('interactive.save_structured',return_value=Path('test.json')) as save:
            self.assertEqual(run_menu(),0)
        capture_mock.assert_called_once_with(False)
        self.assertEqual(json.loads(save.call_args.args[0]),capture_data(c))
        self.assertEqual(out.getvalue().count(' | macOS '),1)
        self.assertIn('Saved: test.json',out.getvalue())

    def test_menu_export_no_capture(self):
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',side_effect=ValueError('bad')),patch('builtins.input',side_effect=['j','q']),patch('interactive.save_structured') as save:
            self.assertEqual(run_menu(),0)
        save.assert_not_called()
        self.assertIn('Run a successful capture first.',out.getvalue())
