"""One-shot GUI bridge: filtered schema-1 JSON on stdout, no files or passwords.
Only a fixed native sampler and two UTC date markers run under macOS authorization.
The battery-only mode uses existing unprivileged native queries.
Never invoke Python, a user-supplied path, or a GUI argument as root.
"""
from contextlib import redirect_stdout
from io import StringIO
import json
from battery_health import show_battery
from datetime import datetime
import os
import select
import shlex
import subprocess
import sys
import tempfile
from interactive import capture
from platform_info import intel_macos
from session_data import structured_text

# Deliberately literal, no interpolation from files, environment or user input.
STANDARD = ['/usr/bin/powermetrics','-i','10000','-n','3','-a','0','-s',
            'tasks,cpu_power,gpu_power,interrupts','-r','wakeups','--show-process-samp-norm']
ADVANCED = ['/usr/bin/powermetrics','-i','10000','-n','6','-a','0','-s',
            'tasks,cpu_power,gpu_power,interrupts','-r','wakeups','--show-process-samp-norm','--show-usage-summary']

def native_sample(argv):
    if argv == STANDARD:
        timeout = 180
    elif argv == ADVANCED:
        timeout = 210
    else:
        raise ValueError('Unexpected sampler command')

    # Keep the privileged AppleScript process out of the measurement window.
    # It launches the fixed sampler detached and returns immediately.
    work = tempfile.mkdtemp(prefix='cstate-gui-')
    output = os.path.join(work, 'powermetrics.txt')
    timing = os.path.join(work, 'timing.txt')
    done = os.path.join(work, 'done.fifo')

    open(output, 'w').close()
    open(timing, 'w').close()
    os.chmod(output, 0o600)
    os.chmod(timing, 0o600)
    os.mkfifo(done, 0o600)

    # Keep both ends open locally so select() can sleep until the privileged
    # sampler writes its exit status. No polling during the capture.
    done_fd = os.open(done, os.O_RDWR | os.O_NONBLOCK)

    try:
        command = ' '.join(shlex.quote(x) for x in argv)
        shell = (
            '(/bin/date -u +%Y-%m-%dT%H:%M:%SZ > ' + shlex.quote(timing) + '; '
            + command + ' > ' + shlex.quote(output) + ' 2>/dev/null; rc=$?; '
            + '/bin/date -u +%Y-%m-%dT%H:%M:%SZ >> ' + shlex.quote(timing) + '; '
            + 'printf "%s\n" "$rc" > ' + shlex.quote(done)
            + ') </dev/null >/dev/null 2>&1 &'
        )

        subprocess.run(
            ['/usr/bin/osascript',
             '-e', 'on run argv',
             '-e', 'do shell script (item 1 of argv) with administrator privileges',
             '-e', 'end run',
             '--', shell],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors='replace',
            check=True,
            timeout=timeout
        )

        ready, _, _ = select.select([done_fd], [], [], timeout)
        if not ready:
            raise subprocess.TimeoutExpired(argv, timeout)

        status = os.read(done_fd, 64).decode('ascii', errors='strict').strip()
        try:
            code = int(status)
        except ValueError:
            raise ValueError('Invalid sampler status')

        if code != 0:
            raise subprocess.CalledProcessError(code, argv)

        with open(output, 'r', errors='replace') as f:
            raw = f.read()

        with open(timing, 'r', errors='strict') as f:
            stamps = [line.strip() for line in f if line.strip()]

        if len(stamps) != 2:
            raise ValueError('Missing sampler timing')

        start, end = (
            datetime.strptime(x, '%Y-%m-%dT%H:%M:%SZ')
            for x in stamps
        )

        if end <= start:
            raise ValueError('Invalid capture timing')

        return raw, stamps[0], stamps[1]

    finally:
        os.close(done_fd)

        for path in (done, timing, output):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass

        try:
            os.rmdir(work)
        except OSError:
            pass



trace_blocks = []

def traced_sample(argv):
    value = native_sample(argv)
    trace_blocks[:] = value[0].split('\n*** Summary system activity', 1)[0].split('*** Sampled system activity')[1:]
    return value

def traced_export(result):
    import re
    from telemetry import IRQ

    payload = json.loads(structured_text(result))
    trace = []

    for vector, (node, label) in result['mapping'].items():
        if label != 'Non-volatile memory controller':
            continue

        series = next((s for s in payload['interrupts']['series']
                       if s['vector'] == vector), {})

        for i, sample in enumerate(result['samples'], 1):
            block = trace_blocks[i-1] if i <= len(trace_blocks) else ""
            rows = [line for line in block.splitlines()
                    if re.search(rf'\bVector\s+0x0*{vector:x}\b',
                                 line, re.I)]

            matches = [m for line in rows
                       if (m := IRQ.search(line)) and int(m[1], 16) == vector]

            trace.append({
                'interval': i,
                'raw_vector_rows': len(rows),
                'recognized_rows': len(matches),
                'native_rates': [float(m[3]) for m in matches if m[2] == node],
                'parsed_rate': sample['irq'].get((vector, node)),
                'exported_rate': next(
                    (v['irq_per_s'] for v in series.get('intervals', [])
                     if v['index'] == i), None)
            })

    payload['nvme_trace'] = trace
    return json.dumps(payload, indent=2, allow_nan=False) + '\n'


def main():
    if sys.argv[1:] not in ([], ['standard'], ['advanced'], ['battery']) or not intel_macos() or os.geteuid() == 0:
        return 2
    if sys.argv[1:] == ['battery']:
        return battery_main()
    advanced = sys.argv[1:] == ['advanced']
    expected = 6 if advanced else 3
    try:
        result = capture(advanced=advanced, sampler=traced_sample)
        # Reject incomplete GUI captures rather than replacing a previous result.
        if len(result['samples']) != expected or any(s['duplicate'] or not s['header'] or not s['packages'] for s in result['samples']):
            return 4
        sys.stdout.write(traced_export(result))
        return 0
    except subprocess.CalledProcessError:
        return 3
    except (OSError, ValueError, subprocess.SubprocessError):
        return 4


def battery_main():
    # Reuse the Terminal collector; suppress its human-readable output.
    # No sampler, authorization, or capture-file access in this mode.
    try:
        with redirect_stdout(StringIO()):
            snapshot = show_battery()
        keys = ('external_power_connected', 'charging', 'voltage_v',
                'instantaneous_current_ma', 'average_current_ma', 'condition',
                'cycle_count', 'maximum_capacity_percent')
        if snapshot['capture_synchronized'] or not any(snapshot[k] is not None for k in keys):
            return 4
        sys.stdout.write(json.dumps(snapshot, allow_nan=False))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return 4


if __name__ == '__main__':
    sys.exit(main())
