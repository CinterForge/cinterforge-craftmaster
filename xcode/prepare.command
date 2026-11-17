#!/bin/bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
/usr/bin/python3 "$ROOT/xcode/prepare.py"
open -a Xcode "$ROOT/CinterForgeCraftMaster.xcodeproj"
