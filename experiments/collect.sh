#!/bin/sh
# collect.sh — capture powermetrics text + plist stream on the current macOS version.
# Run as your normal user on each test machine (Ventura / Sonoma / Sequoia).
set -eu
os=$(sw_vers -productVersion)
build=$(sw_vers -buildVersion)
model=$(sysctl -n hw.model)
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="capture_${os}_${stamp}"
mkdir -p "$out"
{
  echo "os=$os build=$build model=$model"
  sw_vers
  sysctl -n machdep.cpu.brand_string hw.physicalcpu hw.logicalcpu
} > "${out}/system.txt"
sudo powermetrics -s cpu_power -i 10000 -n 3 -f plist > "${out}/cpu_power.pliststream" 2> "${out}/plist.err" || true
sudo powermetrics -s cpu_power -i 10000 -n 3 > "${out}/cpu_power.txt" 2> /dev/null || true
sudo powermetrics -s cpu_power,gpu_power,interrupts -i 10000 -n 1 -f plist > "${out}/all_samplers.pliststream" 2> /dev/null || true
echo "wrote $out"
