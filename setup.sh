#!/bin/bash
# Prepare a fresh local build. Leave the existing app and system Python alone.
set -euo pipefail
umask 077
cd "$(dirname "$0")"

fail() {
    printf 'OpenVacMap: %s\n' "$1" >&2
    exit 1
}

[[ $(uname -s) == Darwin && $(uname -m) == arm64 ]] ||
    fail "Use Terminal on an Apple silicon Mac without Rosetta."
(( EUID != 0 )) || fail "Run as your own user without sudo."
os=$(sw_vers -productVersion)
(( ${os%%.*} >= 26 )) || fail "This build requires macOS 26 or later."
[[ ! -e .venv && ! -L .venv ]] ||
    fail ".venv already exists. Use ./build.sh for a prepared environment or start in a fresh source folder."
[[ ! -L drafts && ! -L requirements.lock && -f requirements.lock && -f build.sh ]] ||
    fail "Start in a fresh copy of the source archive."
xcrun --find swiftc >/dev/null 2>&1 ||
    fail "Install Apple's Command Line Tools with xcode-select --install."
sdk=$(xcrun --sdk macosx --show-sdk-version) || fail "Install the macOS SDK."
(( ${sdk%%.*} >= 26 )) || fail "Update the Command Line Tools to get the macOS 26 SDK or later."

command -v brew >/dev/null || fail "Install Homebrew from https://brew.sh and follow its shell setup instructions."
prefix=$(brew --prefix python@3.14) || fail "Install Python with brew install python@3.14."
python="$prefix/bin/python3.14"
[[ -x "$python" ]] || fail "Run brew install python@3.14, then try again."
"$python" -I -B - <<'PY'
from pathlib import Path
import platform
import sys
if sys.version_info[:2] != (3, 14) or platform.machine() != "arm64":
    raise SystemExit("Use the Apple silicon build of Homebrew Python 3.14.")
sys.path.insert(0, "native")
from notices import python_notices
# Check the local Homebrew dependencies before creating a virtual environment.
list(python_notices())
PY

printf 'Preparing a local Python environment and checking package hashes…\n'
mkdir .venv
"$python" -I -B -m venv .venv
PIP_CONFIG_FILE=/dev/null .venv/bin/python -I -B -m pip --isolated --disable-pip-version-check \
    install --require-hashes --only-binary=:all: -r requirements.lock
exec /bin/bash ./build.sh
