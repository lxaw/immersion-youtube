#!/bin/zsh
# Assemble Immersion.app from the native host and an existing backend folder.
set -euo pipefail
if (( $# != 2 )); then
  print -u2 'Usage: mac/build.sh BACKEND_DIR DESTINATION.app'
  exit 2
fi
source_dir="${0:A:h}"
backend="${1:A}"
target="${2:a}"
if [[ ! -x "$backend/immersion-server" || "$target" != *.app ]]; then
  print -u2 "Expected a folder containing an executable immersion-server and an .app destination."
  exit 2
fi
if [[ -e "$target" ]]; then
  identifier=$(/usr/bin/plutil -extract CFBundleIdentifier raw "$target/Contents/Info.plist")
  if [[ "$identifier" != local.immersion.youtube ]]; then
    print -u2 "A different application already uses this path."
    exit 2
  fi
fi
mkdir -p "${target:h}"
stage=$(/usr/bin/mktemp -d "${TMPDIR:-/private/tmp}/immersion-native.XXXXXXXX")
contents="$stage/Immersion.app/Contents"
resources="$contents/Resources"
mkdir -p "$contents/MacOS" "$resources" "$stage/Immersion.iconset"
cp "$source_dir/Info.plist" "$contents/Info.plist"
swiftc -module-cache-path "${TMPDIR:-/private/tmp}/immersion-native-swift-cache" -target "$(/usr/bin/uname -m)-apple-macosx13.0" -parse-as-library -O "$source_dir/main.swift" -o "$contents/MacOS/Immersion"
swiftc -module-cache-path "${TMPDIR:-/private/tmp}/immersion-native-swift-cache" "$source_dir/icon.swift" -o "$stage/draw-icon"
"$stage/draw-icon" "$stage/Immersion.iconset"
/usr/bin/iconutil -c icns "$stage/Immersion.iconset" -o "$resources/Immersion.icns"
/usr/bin/ditto --noextattr --norsrc "$backend" "$resources/backend"
# A Homebrew or pyenv Python can bring libraries that need a newer macOS than
# the app declares. Raise the declared minimum instead of crashing on older Macs.
declared=$(/usr/bin/plutil -extract LSMinimumSystemVersion raw "$contents/Info.plist")
needed=$(/usr/bin/find "$resources/backend" -type f \( -perm -100 -o -name '*.dylib' -o -name '*.so' \) -print0 |
  /usr/bin/xargs -0 -n 1 /usr/bin/xcrun vtool -arch "$(/usr/bin/uname -m)" -show-build 2>/dev/null |
  /usr/bin/awk '$1 == "cmd" {old = $2 == "LC_VERSION_MIN_MACOSX"} $1 == "minos" || (old && $1 == "version") {print $2}' | /usr/bin/sort -V | /usr/bin/tail -1) || true
if [[ -z "$needed" ]]; then
  print -u2 "Could not read the macOS version required by the backend."
  exit 1
fi
minimum=$(printf '%s\n' "$declared" "$needed" | /usr/bin/sort -V | /usr/bin/tail -1)
/usr/bin/plutil -replace LSMinimumSystemVersion -string "$minimum" "$contents/Info.plist"
print "Requires macOS $minimum or later"
/usr/bin/codesign --force --sign - --timestamp=none "$stage/Immersion.app"
/usr/bin/codesign --verify --strict "$stage/Immersion.app"
if [[ -e "$target" ]]; then
  mv "$target" "$stage/Previous.app"
  print "Previous build saved at $stage/Previous.app"
fi
mv "$stage/Immersion.app" "$target"
print "$target"
