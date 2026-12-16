"""Opt-in, private, non-overwriting text report output."""
from datetime import datetime, timezone
import os
from pathlib import Path


def save_report(report_text, directory, *, shareable=False):
    """Save formatted text, with a distinct filename for shareable reports."""
    prefix = 'cstate_shareable_report' if shareable else 'cstate_report'
    return _save(report_text, directory, prefix, 'log')


def save_structured(text, directory):
    """Save the filtered JSON presentation payload, never the raw capture."""
    return _save(text, directory, 'cstate_data', 'json')


def _save(report_text, directory, prefix, extension):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    directory = Path(directory)
    for suffix in range(1000):
        extra = f'_{suffix}' if suffix else ''
        path = directory / f'{prefix}_{stamp}{extra}.{extension}'
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
                stream.write(report_text)
        except OSError:
            # The file is ours because creation used O_EXCL.
            try:
                path.unlink()
            except OSError:
                pass
            raise
        return path
    raise FileExistsError('Could not allocate a unique log filename')
