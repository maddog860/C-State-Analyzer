"""Conservative PCIe interrupt attribution; no hardware writes."""
import collections
import re
import struct
import subprocess

MSI = "IOPCIMessagedInterruptController"

# Fixed model-family labels for PCI IDs we have explicitly validated. These are
# model identifiers, not unique hardware identities.
WIFI_IDS = {
    (0x8086, 0x2725): 'Intel AX210/AX1675-family Wi-Fi',
    (0x14e4, 0x43a0): 'Broadcom BCM4360-family Wi-Fi',
    (0x14e4, 0x43ba): 'Broadcom BCM43602-family Wi-Fi',
    (0x14e4, 0x43a3): 'Broadcom BCM4350-family Wi-Fi',
}
KNOWN_WIFI_LABELS = frozenset(WIFI_IDS.values())

def read_ioreg(cls):
    return subprocess.run(['/usr/sbin/ioreg', '-r', '-c', cls, '-d', '1', '-l'],
                          check=True, capture_output=True, text=True, timeout=10).stdout


def pci_mapping(controller, devices):
    # Restrict this decoder to the observed x86, single-controller format.
    base = re.findall(r'"Base Vector Number"\s*=\s*(0x[0-9a-fA-F]+|\d+)\b', controller)
    count = re.findall(r'"Vector Count"\s*=\s*(0x[0-9a-fA-F]+|\d+)\b', controller)
    names = re.findall(r'"InterruptControllerName"\s*=\s*"([^"]+)"', controller)
    if len(base) != 1 or len(count) != 1 or names != [MSI]:
        return {}, f"Unsupported controller layout: {len(base)} base, {len(count)} count, {len(names)} name properties; expected one of each."
    base, count = int(base[0], 0), int(count[0], 0)
    if not 0 <= base <= 255 or count <= 0:
        return {}, "Invalid controller range."
    candidates = collections.defaultdict(list)
    labels = {0x0200: 'Ethernet controller', 0x0280: 'Other network controller',
              0x0108: 'Non-volatile memory controller', 0x0300: 'Graphics controller',
              0x0403: 'Audio controller', 0x0c03: 'USB controller'}
    for block in re.split(r'(?m)^.*\+-o ', devices)[1:]:
        node = block.splitlines()[0].split(' <class')[0].strip().split('@')[0]
        if not re.fullmatch(r'[A-Za-z0-9_,.-]+', node):
            continue
        controllers = re.search(r'"IOInterruptControllers"\s*=\s*\(([^)]*)\)', block)
        specs = re.search(r'"IOInterruptSpecifiers"\s*=\s*\(([^)]*)\)', block)
        cls = re.search(r'"class-code"\s*=\s*<([0-9a-fA-F]{8})>', block)
        if not (controllers and specs and cls):
            continue
        cs = re.findall(r'"([^"]+)"', controllers[1]); ss = re.findall(r'<([0-9a-fA-F]+)>', specs[1])
        if len(cs) != len(ss):
            continue
        code = int.from_bytes(bytes.fromhex(cls[1]), 'little')
        label = labels.get((code >> 8) & 0xffff, 'Other PCIe device')
        # PCI vendor/device codes are model identifiers, not unique unit IDs.
        ids = []
        for prop in ('vendor-id', 'device-id'):
            match = re.search(r'"' + prop + r'"\s*=\s*<([0-9a-fA-F]{8})>', block)
            ids.append(int.from_bytes(bytes.fromhex(match[1]), 'little') if match else None)
        if (code >> 8) & 0xffff == 0x0280:
            label = WIFI_IDS.get(tuple(ids), label)
        for c, s in zip(cs, ss):
            if c != MSI or len(s) != 16:
                continue
            index, flags = struct.unpack('<II', bytes.fromhex(s))
            if flags != 0x10000 or index >= count or base + index > 255:
                continue
            candidates[base + index].append((node, label))
    mapping = {v: a[0] for v, a in candidates.items() if len(a) == 1}
    ambiguous = sum(len(a) > 1 for a in candidates.values())
    return mapping, f"Single MSI controller: {len(mapping)} unique vectors; {ambiguous} ambiguous vectors excluded."

