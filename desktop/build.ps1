# Windows release build: engine sidecar + Tauri installer (NSIS/MSI)
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
python -m pip install -e ..[cad,desktop]
pyinstaller --noconfirm --distpath build\engine arcloop-engine.spec
$triple = (rustc -vV | Select-String "host:").ToString().Split(" ")[1]
Copy-Item build\engine\arcloop-engine.exe "src-tauri\binaries\arcloop-engine-$triple.exe" -Force
cargo install tauri-cli --version "^2" --locked
Push-Location src-tauri; cargo tauri build; Pop-Location
Pop-Location
Write-Host "Installer: desktop\src-tauri\target\release\bundle\"
