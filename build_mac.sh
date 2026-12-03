#!/bin/bash
# Builds CueScribe.app and a .dmg on macOS. Needs Python 3.12 from python.org.
set -e
cd "$(dirname "$0")"
python3 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip && pip install -r requirements.txt pyinstaller
(cd packaging && pyinstaller --noconfirm --distpath ../dist --workpath ../build cuescribe.spec)
rm -rf dmg && mkdir dmg && cp -R dist/CueScribe.app dmg/ && ln -s /Applications dmg/Applications
hdiutil create -volname CueScribe -srcfolder dmg -ov -format UDZO dist/CueScribe-macOS.dmg
echo "Done: dist/CueScribe-macOS.dmg"
