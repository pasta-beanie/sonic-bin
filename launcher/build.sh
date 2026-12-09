#!/bin/zsh
# Builds "Sonic Bin.app" (the menu-bar launcher) into ~/Applications, pointed at this repo.
# Run again after changing launcher/SonicBin.swift. Needs Xcode's command-line tools (swiftc).
# --preview also refreshes launcher/icon-preview.png (in the repo) after changing launcher/icon.swift.
set -e
here="${0:A:h}"
repo="${here:h}"
app="$HOME/Applications/Sonic Bin.app"
rm -rf "$app"
mkdir -p "$app/Contents/MacOS"
swiftc -O -o "$app/Contents/MacOS/SonicBin" "$here/SonicBin.swift"
mkdir -p "$app/Contents/Resources"
tmp="$(mktemp -d)"
swift "$here/icon.swift" "$tmp/AppIcon.iconset" >/dev/null
iconutil -c icns -o "$app/Contents/Resources/AppIcon.icns" "$tmp/AppIcon.iconset"
[[ "$1" == "--preview" ]] && cp "$tmp/AppIcon.iconset/icon_512x512@2x.png" "$here/icon-preview.png"
rm -rf "$tmp"
cat > "$app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Sonic Bin</string>
  <key>CFBundleIdentifier</key><string>io.bnsh.sonicbin.launcher</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleExecutable</key><string>SonicBin</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>SonicBinRepo</key><string>$repo</string>
</dict></plist>
EOF
codesign --force -s - "$app" >/dev/null 2>&1
touch "$app"   # Finder picks up the new icon
echo "built: $app"
