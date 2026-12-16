"""Keep CLI help plain and release version consistent across interpreters."""
import unittest
from unittest.mock import patch, Mock
from contextlib import redirect_stdout
from io import StringIO
from cli_options import build_parser
from version import VERSION


class CLICompatibilityTests(unittest.TestCase):
    def test_plain_help_in_tty_and_pipe(self):
        outputs = []
        for tty in (True, False):
            with redirect_stdout(StringIO()) as out, patch.object(out, 'isatty', return_value=tty):
                outputs.append(build_parser().format_help())
        self.assertEqual(*outputs)
        self.assertNotIn('\x1b[', outputs[0])
        self.assertIn('--interactive', outputs[0])

    def test_legacy_constructor_does_not_receive_color(self):
        with patch('cli_options.sys.version_info', (3, 13)), patch('cli_options.argparse.ArgumentParser') as constructor:
            build_parser()
        self.assertNotIn('color', constructor.call_args.kwargs)

    def test_new_constructor_explicitly_disables_color(self):
        with patch('cli_options.sys.version_info', (3, 14)), patch('cli_options.argparse.ArgumentParser') as constructor:
            build_parser()
        self.assertIs(constructor.call_args.kwargs['color'], False)

    def test_version_flag(self):
        with redirect_stdout(StringIO()) as out, self.assertRaises(SystemExit) as exc:
            build_parser().parse_args(['--version'])
        self.assertEqual(exc.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), VERSION)
