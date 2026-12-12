#!/usr/bin/env bash
# macOS/Linux release build: engine sidecar + Tauri bundle (dmg / AppImage / deb)
set -euo pipefail
cd "$(dirname "$0")"
python -m pip install -e "..[cad,desktop]"
pyinstaller --noconfirm --distpath build/engine arcloop-engine.spec
triple=$(rustc -vV | sed -n 's/host: //p')
cp build/engine/arcloop-engine "src-tauri/binaries/arcloop-engine-$triple"
cargo install tauri-cli --version "^2" --locked
(cd src-tauri && cargo tauri build)
echo "Bundles: desktop/src-tauri/target/release/bundle/"
