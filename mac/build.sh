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
/usr/bin/codesign --force --sign - --timestamp=none "$stage/Immersion.app"
/usr/bin/codesign --verify --strict "$stage/Immersion.app"
if [[ -e "$target" ]]; then
  mv "$target" "$stage/Previous.app"
  print "Previous build saved at $stage/Previous.app"
fi
mv "$stage/Immersion.app" "$target"
print "$target"
