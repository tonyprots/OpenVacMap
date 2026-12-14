#!/bin/bash
# Build offline using the exact versions pinned in requirements.lock.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
mkdir -p drafts
build=$(mktemp -d "$PWD/drafts/build-XXXXXXXX")
app="$build/OpenVacMap.app"
contents="$app/Contents"
helper="$contents/Helpers/openvacmap-driver"
python="$PWD/.venv/bin/python"
export PYINSTALLER_CONFIG_DIR="$build/cache"
export PYTHONDONTWRITEBYTECODE=1
export COPYFILE_DISABLE=1
printf 'Build directory — %s\n' "$build"
mkdir -p "$contents/MacOS" "$contents/Resources/ui" "$contents/Helpers"
"$python" -I -B - <<'PY'
from importlib.metadata import version
from pathlib import Path
for line in Path("requirements.lock").read_text().splitlines():
    if line.strip() and not line.startswith("#"):
        package, pinned = line.split()[0].split("==")
        if version(package) != pinned:
            raise SystemExit(f"Check the version of {package} in .venv")
PY

"$python" -I -B tests/api_inventory.py --check
"$python" -I -B tests/locales.py --check
"$python" -I -B -m PyInstaller --onedir --name openvacmap-driver --target-arch arm64 \
    --distpath "$build/dist" --workpath "$build/work" --specpath "$build" \
    --runtime-hook "$PWD/native/ssl_hook.py" --collect-data certifi \
    --collect-binaries Crypto --collect-binaries Cryptodome \
    --hidden-import Crypto.Cipher.AES --hidden-import Cryptodome.Cipher.AES \
    --log-level WARN --noupx "$PWD/driver/driver.py"

# Helpers contains only the executable and a relative link to its resources.
mv "$build/dist/openvacmap-driver/openvacmap-driver" "$helper"
mv "$build/dist/openvacmap-driver/_internal" "$contents/Resources/runtime"
ln -s ../Resources/runtime "$contents/Helpers/_internal"
cp native/Info.plist "$contents/Info.plist"
for folder in locales/*; do
    mkdir -p "$contents/Resources/$folder"
    cp "$folder"/{app,driver,native}.json "$contents/Resources/$folder/"
done
"$python" -I -B tests/native_locale.py --resources "$contents/Resources"
"$python" -I -B native/notices.py > "$contents/Resources/THIRD-PARTY-NOTICES.txt"
if [[ -f native/AppIcon.icns ]]; then cp native/AppIcon.icns "$contents/Resources/"; fi
for item in ui/*.html ui/*.css ui/*.js ui/*.svg; do
    if [[ -f "$item" && ! -L "$item" ]]; then cp "$item" "$contents/Resources/ui/"; fi
done
for doc in LICENSE THIRD_PARTY_NOTICES.md licenses/Apache-2.0.txt; do
    mkdir -p "$contents/Resources/$(dirname "$doc")"
    cp "$doc" "$contents/Resources/$doc"
done
plutil -lint "$contents/Info.plist" native/app.entitlements native/driver.entitlements
cp native/OpenVacMap.swift "$build/main.swift"
swiftc -O -target arm64-apple-macosx26.0 -module-cache-path "$PWD/drafts/swift-cache" \
    "$build/main.swift" native/LoginVault.swift -o "$contents/MacOS/OpenVacMap"

# Before enabling inheritance, test the helper offline without an account or
# a robot. After final signing, only the app launches the helper.
"$python" -I -B - "$build/probe.entitlements" <<'PY'
import plistlib
from pathlib import Path
import sys
options = plistlib.loads(Path("native/driver.entitlements").read_bytes())
Path(sys.argv[1]).write_bytes(plistlib.dumps({k:v for k,v in options.items() if k.startswith("com.apple.security.cs.")}))
PY
codesign --force --sign - --options runtime --identifier org.openvacmap.app.driver \
    --entitlements "$build/probe.entitlements" "$helper"
"$python" -I -B - "$helper" <<'PY'
import json
import subprocess
import sys
driver = subprocess.run([sys.argv[1]], input=b'{"op":"status"}\n', capture_output=True,
                        timeout=25, env={"PATH":"/usr/bin:/bin", "LANG":"en_US.UTF-8", "OPENVACMAP_CHECK_LIBS":"1"})
if driver.returncode != 0:
    print(driver.stderr.decode(errors="replace")[:2000], file=sys.stderr)
    raise SystemExit(f"Driver exited with status {driver.returncode}")
reply = json.loads(driver.stdout)
if reply.get("ok") is not False or reply.get("error") != "Выберите пылесос Roborock.":
    raise SystemExit("The driver accepted an unauthenticated request")
print("Driver checked without authentication.")
PY
codesign --force --sign - --options runtime --identifier org.openvacmap.app.driver \
    --entitlements native/driver.entitlements "$helper"
codesign --force --sign - --options runtime --entitlements native/app.entitlements "$app"
codesign --verify --strict --verbose=2 "$helper"
codesign --verify --deep --strict --verbose=2 "$app"
printf 'Build complete — %s\n' "$app"
