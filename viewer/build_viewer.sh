#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ "$(uname -s)" != Darwin ]]; then echo 'The SwiftUI viewer must be built on macOS.' >&2; exit 1; fi
if ! /usr/bin/xcrun --find swiftc >/dev/null 2>&1; then
    echo 'Apple Command Line Tools are required. Run xcode-select --install if needed.' >&2; exit 1
fi
APP="$PWD/C-State Analyzer Viewer.app"
if [[ -e "$APP" || -L "$APP" ]]; then echo 'An app already exists here. Move it aside before rebuilding.' >&2; exit 1; fi
TMP=$(mktemp -d "$PWD/.viewer-build.XXXXXX")
trap 'rm -rf -- "$TMP"' EXIT
mkdir -p "$TMP/Viewer.app/Contents/MacOS"
/usr/bin/xcrun --sdk macosx swiftc -O -parse-as-library -swift-version 5 -target "$(uname -m)-apple-macosx13.0" \
    Sources/Capture.swift Sources/Comparison.swift Sources/Evidence.swift Sources/Priorities.swift Sources/ComparisonView.swift Sources/LiveCapture.swift Sources/DiagnosticReport.swift Sources/Viewer.swift -o "$TMP/Viewer.app/Contents/MacOS/CStateViewer"
mkdir -p "$TMP/Viewer.app/Contents/Resources/engine"
for source in ../engine/*.py; do
    case "$(basename "$source")" in test_*) continue ;; esac
    cp "$source" "$TMP/Viewer.app/Contents/Resources/engine/"
done
cp Info.plist "$TMP/Viewer.app/Contents/Info.plist"
/usr/bin/codesign --force --sign - "$TMP/Viewer.app"
mv "$TMP/Viewer.app" "$APP"
printf 'Built: %s\n' "$APP"
