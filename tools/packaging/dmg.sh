#!/usr/bin/env bash
set -euo pipefail
apps="${1:?Pass the staged desktop directory}"
out="${2:?Pass a new .dmg destination}"
[[ ! -e "$out" && ! -L "$out" ]] || { echo 'Choose a new disk image path' >&2; exit 1; }
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
mkdir "$tmp/ASR"
for app in 'ASR Dictation.app' 'ASR 文件转写.app'; do
  codesign --verify --deep --strict "$apps/$app"
  ditto "$apps/$app" "$tmp/ASR/$app"
done
ln -s /Applications "$tmp/ASR/Applications"
hdiutil create -quiet -volname 'asr-tool' -srcfolder "$tmp/ASR" -format UDZO "$tmp/desktop.dmg"
if [[ -n "${ASR_NOTARY_PROFILE:-}" ]]; then
  [[ "${ASR_CODESIGN_IDENTITY:-}" == "Developer ID Application:"* ]] ||
    { echo 'Set ASR_CODESIGN_IDENTITY to a Developer ID Application identity' >&2; exit 1; }
  codesign --timestamp --sign "$ASR_CODESIGN_IDENTITY" "$tmp/desktop.dmg"
  xcrun notarytool submit "$tmp/desktop.dmg" --keychain-profile "$ASR_NOTARY_PROFILE" --wait
  xcrun stapler staple "$tmp/desktop.dmg"
  xcrun stapler validate "$tmp/desktop.dmg"
fi
hdiutil verify -quiet "$tmp/desktop.dmg"
mv "$tmp/desktop.dmg" "$out"
