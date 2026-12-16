#!/bin/bash
set -Eeuo pipefail

# Xcode's native debugger launches the real CMake-built C++ executable.
# This build is separate from Setup/Build/Stage/Test outputs.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILDS="$(cd "$ROOT/.." && pwd)/Builds"
BUILD_DIR="$BUILDS/CinterForgeCraftMaster/Intermediates/XcodeDebug"
LOG_DIR="${CINTERFORGE_ROOT:-$HOME/Library/Application Support/CinterForge}/Logs/CinterForgeCraftMaster/Xcode"
mkdir -p "$BUILD_DIR" "$LOG_DIR"
LOG_FILE="$LOG_DIR/$(date -u +%Y%m%d-%H%M%S)-build.log"

# Stream the full native build output to Xcode's console and to a persistent log.
exec > >(tee -a "$LOG_FILE") 2>&1
printf '[CRAFTMASTER XCODE] START Debug build: %s\n' "$ROOT"
trap 'rc=$?; printf "[CRAFTMASTER XCODE] %s exit=%s log=%s\n" "$(if [ "$rc" -eq 0 ]; then echo PASS; else echo FAIL; fi)" "$rc" "$LOG_FILE"; exit "$rc"' EXIT

if ! command -v cmake >/dev/null 2>&1; then
  echo '[CRAFTMASTER XCODE] FAIL: CMake is not on PATH (run ./Cinter setup mac)' >&2
  exit 1
fi
LEVELDB="${CINTER_LEVELDB_SOURCE:-$ROOT/../cinterforge-leveldb}"
if [[ ! -f "$LEVELDB/CMakeLists.txt" ]]; then
  echo "[CRAFTMASTER XCODE] FAIL: missing sibling LevelDB at $LEVELDB" >&2
  exit 1
fi
ARCHIVE_PREFIX="${CINTER_LIBARCHIVE_PREFIX:-}"
if [[ -z "$ARCHIVE_PREFIX" ]] && command -v brew >/dev/null 2>&1; then
  ARCHIVE_PREFIX="$(brew --prefix libarchive 2>/dev/null || true)"
fi
ARCHIVE_OPTS=()
if [[ -n "$ARCHIVE_PREFIX" && -f "$ARCHIVE_PREFIX/include/archive.h" && -f "$ARCHIVE_PREFIX/lib/libarchive.dylib" ]]; then
  ARCHIVE_OPTS+=("-DLibArchive_INCLUDE_DIR=$ARCHIVE_PREFIX/include" "-DLibArchive_LIBRARY=$ARCHIVE_PREFIX/lib/libarchive.dylib")
fi

# The existing CMakeLists.txt remains the ONLY source/dependency build definition.
cmake -S "$ROOT" -B "$BUILD_DIR" -G 'Unix Makefiles' \
  -DCMAKE_BUILD_TYPE=Debug \
  -DCMAKE_C_FLAGS_DEBUG='-g -O0 -fno-omit-frame-pointer' \
  -DCMAKE_CXX_FLAGS_DEBUG='-g -O0 -fno-omit-frame-pointer' \
  "-DCINTER_LEVELDB_SOURCE=$LEVELDB" "${ARCHIVE_OPTS[@]}"
cmake --build "$BUILD_DIR" --config Debug --parallel 4

test -x "$BUILD_DIR/CinterForgeCraftMaster" || { echo '[CRAFTMASTER XCODE] FAIL: missing executable' >&2; exit 1; }
printf '[CRAFTMASTER XCODE] Debug executable: %s\n' "$BUILD_DIR/CinterForgeCraftMaster"
