#!/usr/bin/env python3
"""Probe IOReport (private API) for channels exposing Intel package C-state
residency counters. Enumerates all groups/channels via IOReportCopyAllChannels
and reports anything matching C-state / residency / package patterns.

Run as root on the Intel test machine: sudo python3 ioreport_probe.py
Sampling (not just enumeration) uses IOReportCreateSubscription with a runloop;
see https://github.com/freedomtan/test-ioreport for a complete example.
"""
import ctypes
import json
import re
import sys

IOKIT = "/System/Library/Frameworks/IOKit.framework/IOKit"
CF = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"

iokit = ctypes.CDLL(IOKIT)
cf = ctypes.CDLL(CF)

iokit.IOReportCopyAllChannels.restype = ctypes.c_void_p
iokit.IOReportCopyAllChannels.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
cf.CFDictionaryGetCount.restype = ctypes.c_long
cf.CFDictionaryGetCount.argtypes = [ctypes.c_void_p]
cf.CFDictionaryGetKeysAndValues.restype = None
cf.CFDictionaryGetKeysAndValues.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p)]
cf.CFStringGetCString.restype = ctypes.c_bool
cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]


def cfstr(ref):
    if not ref:
        return None
    buf = ctypes.create_string_buffer(256)
    if cf.CFStringGetCString(ctypes.c_void_p(ref), buf, 256, 0x08000100):
        return buf.value.decode("utf-8", "replace")
    return None


def dict_items(ref):
    n = cf.CFDictionaryGetCount(ctypes.c_void_p(ref))
    keys = (ctypes.c_void_p * n)()
    vals = (ctypes.c_void_p * n)()
    cf.CFDictionaryGetKeysAndValues(ctypes.c_void_p(ref), keys, vals)
    return [(cfstr(keys[i]), vals[i]) for i in range(n)]


def main():
    pattern = re.compile(r"(?i)(c.?state|residen|package|idle)")
    groups = iokit.IOReportCopyAllChannels(0, 0)
    if not groups:
        print("IOReportCopyAllChannels returned NULL — symbol missing or no access; run as root.")
        sys.exit(1)
    matches = {}
    all_groups = []
    for gname, gval in dict_items(groups):
        all_groups.append(gname)
        if isinstance(gval, int):
            channels = dict_items(gval)
            for cname, _ in channels:
                if cname and pattern.search(cname):
                    matches.setdefault(gname, []).append(cname)
    result = {
        "groups": all_groups,
        "matching_channels": matches,
        "note": "Intel package C-state residency is expected under an AppleIntelCPUPowerManagement-style reporter; on Apple Silicon it lives in AppleCLPC.",
    }
    print(json.dumps(result, indent=2))
    if "--out" in sys.argv:
        open(sys.argv[sys.argv.index("--out") + 1], "w").write(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
