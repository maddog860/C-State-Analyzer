#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/cstate-decoder.XXXXXX")
trap 'rm -rf -- "$TMP"' EXIT
swiftc -swift-version 5 Sources/Capture.swift Sources/Comparison.swift Sources/Evidence.swift Sources/Priorities.swift Sources/LiveCapture.swift Sources/DiagnosticReport.swift Tests/DecoderTests.swift -o "$TMP/test_decoder"
"$TMP/test_decoder" Tests/Fixtures/*.json "$@"
