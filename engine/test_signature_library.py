"""Known-answer screens, conservative exclusions, and export integration."""
import copy
import json
import unittest
from signature_library import evaluate, STATES
from session_data import capture_data
from interactive import share_text
from test_interactive import session, CAPTURE, HEALTHY


def row(index, *, deep=0, bound=80, cpu=1, duplicate=False):
    return dict(index=index, duplicate=duplicate, cpu_activity_percent=cpu,
                core_c7_overlap_lower_bound_percent=bound,
                package_residency_percent={k: deep if k == 'c8' else 0 for k in STATES})


def graphics(*values):
    return {'intervals': [dict(index=i+1, gpu_active_percent=v) for i,v in enumerate(values)]}


def ids(result):
    return [m['rule_id'] for m in result['matches']]


class LibraryTests(unittest.TestCase):
    def test_healthy_and_busy(self):
        result = evaluate([row(1,deep=60),row(2,deep=50),row(3,cpu=10)], graphics(0,1,100))
        self.assertEqual(ids(result), ['idle.deep-observed'])
        self.assertEqual(result['matches'][0]['intervals'], [1,2])
        self.assertEqual((result['quiet_intervals'],result['valid_intervals']), (2,3))

    def test_repeatable_zero_and_graphics(self):
        result = evaluate([row(1),row(2),row(3,duplicate=True)], graphics(99.99,100.04,0))
        self.assertEqual(ids(result), ['idle.zero-high-overlap','graphics.active-with-zero-idle'])
        self.assertEqual(result['matches'][1]['intervals'], [1,2])
        self.assertIn('100.04%', result['matches'][1]['evidence'])

    def test_graphics_only_with_weak_overlap(self):
        result = evaluate([row(1,bound=60),row(2,bound=None)], graphics(100,100))
        self.assertEqual(ids(result), ['graphics.active-with-zero-idle'])
        self.assertEqual(result['matches'][0]['kind'], 'Investigative pattern')
        self.assertIn('0 meet', result['matches'][0]['evidence'])

    def test_missing_mixed_and_single_suppress(self):
        missing = row(3); missing['package_residency_percent']['c10'] = None
        impossible = row(3,deep=101)
        for rows in ([row(1)], [row(1),row(2,duplicate=True)],
                     [row(1),row(2),missing], [row(1),row(2),impossible],
                     [row(1),row(2),row(3,deep=10)],
                     [row(1),row(2),row(3,cpu=10,deep=10)],
                     [row(1,cpu=None),row(2,cpu=10)]):
            with self.subTest(rows=rows): self.assertEqual(ids(evaluate(rows, graphics(100,100,100))), [])

    def test_missing_or_ambiguous_graphics(self):
        rows = [row(1),row(2)]
        for g in (None, graphics(100,None), graphics(100,94.99),
                  {'intervals':[{'index':1,'gpu_active_percent':100}, {'index':1,'gpu_active_percent':100}, {'index':2,'gpu_active_percent':100}]}):
            self.assertEqual(ids(evaluate(rows,g)), ['idle.zero-high-overlap'])

    def test_known_issue_independent(self):
        result = evaluate([row(1,cpu=20),row(2,duplicate=True)], None, [1,2])
        self.assertEqual(ids(result), ['software.virtualsmc-sequoia-perfpower'])
        self.assertEqual(result['matches'][0]['intervals'], [1])

    def test_export_and_text(self):
        c = session(HEALTHY*2)
        before = copy.deepcopy(c)
        data = capture_data(c)
        self.assertEqual(ids(data['signature_library']), ['idle.deep-observed'])
        self.assertEqual(c, before)
        self.assertEqual(data['schema_version'], 1)
        for detail in (True,False):
            text = share_text(c, detailed=detail)
            self.assertIn('[idle.deep-observed]', text)
            self.assertNotIn('PrivateApplication', text)
        json.dumps(data, allow_nan=False)
        self.assertEqual(ids(capture_data(session(CAPTURE*2))['signature_library']), ['idle.zero-high-overlap'])
