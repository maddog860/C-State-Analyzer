"""Bounded read-only host discovery."""
import subprocess
import sys
import platform


def intel_macos():
    return sys.platform == 'darwin' and platform.machine() == 'x86_64'


def cpu_count(key):
    if not intel_macos():
        return None
    try:
        n = int(subprocess.run(['/usr/sbin/sysctl', '-n', key],
                              check=True, capture_output=True, text=True, timeout=5).stdout.strip())
        return n if 1 <= n <= (512 if key == "hw.logicalcpu" else 256) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def physical_cores():
    return cpu_count("hw.physicalcpu")

def logical_cpus():
    return cpu_count("hw.logicalcpu")
