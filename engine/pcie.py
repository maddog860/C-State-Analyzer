"""Conservative PCIe interrupt attribution; no hardware writes."""
import collections
import re
import struct
import subprocess

MSI = "IOPCIMessagedInterruptController"

# Fixed PCI model-family labels, cross-checked against driver documentation
# and PCI ID references (see engine/README.md). These identify controller
# families, not unique devices or guaranteed macOS driver compatibility.
# Shared IDs deliberately retain a family name rather than guessing a SKU.
WIFI_IDS = {
    # Intel legacy Centrino
    (0x8086, 0x0082): 'Intel Centrino 6205-family Wi-Fi',
    (0x8086, 0x0085): 'Intel Centrino 6205-family Wi-Fi',
    (0x8086, 0x088e): 'Intel Centrino 6235-family Wi-Fi',
    (0x8086, 0x088f): 'Intel Centrino 6235-family Wi-Fi',
    (0x8086, 0x422b): 'Intel Centrino 6300-family Wi-Fi',
    (0x8086, 0x4238): 'Intel Centrino 6300-family Wi-Fi',
    # Intel discrete 802.11n/ac
    (0x8086, 0x08b1): 'Intel Wireless 7260-family Wi-Fi',
    (0x8086, 0x08b2): 'Intel Wireless 7260-family Wi-Fi',
    (0x8086, 0x08b3): 'Intel Wireless 3160-family Wi-Fi',
    (0x8086, 0x08b4): 'Intel Wireless 3160-family Wi-Fi',
    (0x8086, 0x095a): 'Intel Wireless 7265-family Wi-Fi',
    (0x8086, 0x095b): 'Intel Wireless 7265-family Wi-Fi',
    (0x8086, 0x3165): 'Intel Wireless-AC 3165-family Wi-Fi',
    (0x8086, 0x3166): 'Intel Wireless-AC 3165-family Wi-Fi',
    (0x8086, 0x24fb): 'Intel Wireless-AC 3168-family Wi-Fi',
    (0x8086, 0x24f3): 'Intel Wireless 8260-family Wi-Fi',
    (0x8086, 0x24f4): 'Intel Wireless 8260-family Wi-Fi',
    (0x8086, 0x24f5): 'Intel Wireless-AC 4165-family Wi-Fi',
    (0x8086, 0x24f6): 'Intel Wireless-AC 4165-family Wi-Fi',
    (0x8086, 0x24fd): 'Intel Wireless-AC 8265/8275-family Wi-Fi',
    (0x8086, 0x2526): 'Intel Wireless-AC 9260-family Wi-Fi',
    # Integrated CNVi IDs may be shared by different radio modules.
    (0x8086, 0x9df0): 'Intel 300-series CNVi Wi-Fi',
    (0x8086, 0xa370): 'Intel 300-series CNVi Wi-Fi',
    (0x8086, 0x31dc): 'Intel Gemini Lake CNVi Wi-Fi',
    (0x8086, 0x02f0): 'Intel 400-series CNVi Wi-Fi',
    (0x8086, 0x06f0): 'Intel 400-series CNVi Wi-Fi',
    (0x8086, 0x34f0): 'Intel Ice Lake CNVi Wi-Fi',
    (0x8086, 0xa0f0): 'Intel Tiger Lake CNVi Wi-Fi',
    (0x8086, 0x43f0): 'Intel 500-series CNVi Wi-Fi',
    (0x8086, 0x51f0): 'Intel 600/700-series CNVi Wi-Fi',
    # Intel discrete 802.11ax
    (0x8086, 0x2723): 'Intel AX200/AX1650-family Wi-Fi',
    (0x8086, 0x2725): 'Intel AX210/AX1675-family Wi-Fi',
    # Broadcom wireless chip families
    (0x14e4, 0x432b): 'Broadcom BCM4322-family Wi-Fi',
    (0x14e4, 0x4331): 'Broadcom BCM4331-family Wi-Fi',
    (0x14e4, 0x4353): 'Broadcom BCM43224-family Wi-Fi',
    (0x14e4, 0x4357): 'Broadcom BCM43225-family Wi-Fi',
    (0x14e4, 0x43a0): 'Broadcom BCM4360-family Wi-Fi',
    (0x14e4, 0x43a1): 'Broadcom BCM4360-family Wi-Fi',
    (0x14e4, 0x43a2): 'Broadcom BCM4360-family Wi-Fi',
    (0x14e4, 0x43b1): 'Broadcom BCM4352-family Wi-Fi',
    (0x14e4, 0x43b2): 'Broadcom BCM4352-family Wi-Fi',
    (0x14e4, 0x43ba): 'Broadcom BCM43602-family Wi-Fi',
    (0x14e4, 0x43bb): 'Broadcom BCM43602-family Wi-Fi',
    (0x14e4, 0x43bc): 'Broadcom BCM43602-family Wi-Fi',
    (0x14e4, 0x43a3): 'Broadcom BCM4350-family Wi-Fi',
    (0x14e4, 0x43ec): 'Broadcom BCM4356-family Wi-Fi',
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

