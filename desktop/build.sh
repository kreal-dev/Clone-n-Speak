#!/usr/bin/env bash
# Builds the Linux app: dist/CloneNSpeak-Linux-v<version>-x86_64.AppImage, one file, nothing to install.
#   desktop/build.sh           build
#   desktop/build.sh --test    run the tests first, then open the built app (under Xvfb without a screen) and visit every page
# Needs uv, curl, libportaudio2; for --test without a screen also xvfb. Build on the oldest system you want to support
# (Ubuntu 22.04 in CI): a program built against its glibc runs on everything newer.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
test=0; [[ "${1:-}" == "--test" ]] && test=1
version="$(python3 -c "import plistlib; print(plistlib.load(open('Sources/Info.plist', 'rb'))['CFBundleShortVersionString'])")"
venv=build/app-env py=build/app-env/bin/python

[[ -x "$py" ]] || uv venv "$venv" --python 3.12
uv pip install --quiet --python "$py" -r desktop/requirements-app.txt
[[ $test == 0 ]] || "$py" -m unittest tests.test_desktop
"$py" -m PyInstaller --noconfirm --clean --log-level WARN --distpath build/linux --workpath build/pyinstaller desktop/clonenspeak.spec

app=build/CloneNSpeak.AppDir
rm -rf "$app"
mkdir -p "$app/usr"
cp -a build/linux/clonenspeak "$app/usr/app"
portaudio="$(ldconfig -p | awk '/libportaudio\.so\.2 .*x86-64/ { print $NF; exit }')"
[[ -n "$portaudio" ]] || { echo "libportaudio2 is not installed" >&2; exit 1; }
cp -L "$portaudio" "$app/usr/app/libportaudio.so.2"
# its own helper library, where the distribution splits it
jack="$(ldconfig -p | awk '/libjack\.so\.0 .*x86-64/ { print $NF; exit }')"
[[ -z "$jack" ]] || cp -L "$jack" "$app/usr/app/libjack.so.0"
cp desktop/ui/icon.png "$app/clonenspeak.png"
cat > "$app/clonenspeak.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Clone'n'Speak
Comment=Voice cloning, speech and voice conversion on this computer
Comment[ru]=Клонирование голоса, озвучка и конвертация голоса на этом компьютере
Exec=AppRun
Icon=clonenspeak
Categories=AudioVideo;Audio;
Terminal=false
EOF
cat > "$app/AppRun" <<'EOF'
#!/bin/sh
here="$(dirname "$(readlink -f "$0")")"
export CNS_PORTAUDIO="$here/usr/app/libportaudio.so.2"
# Chromium inside Qt needs user namespaces for its sandbox; some systems forbid them to programs outside /usr
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ] && [ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns)" = 1 ] \
  || [ "$(cat /proc/sys/kernel/unprivileged_userns_clone 2>/dev/null || echo 1)" = 0 ]; then export QTWEBENGINE_DISABLE_SANDBOX=1; fi
exec "$here/usr/app/clonenspeak" "$@"
EOF
chmod +x "$app/AppRun"

# appimagetool and its runtime, pinned and checked
tools=build/tools; mkdir -p "$tools"
fetch() { [[ -f "$tools/$1" ]] || curl -fsSL -o "$tools/$1" "$2"; echo "$3  $tools/$1" | sha256sum -c --quiet; }
fetch appimagetool "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage" "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
fetch runtime "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64" "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
chmod +x "$tools/appimagetool"
mkdir -p dist
out="dist/CloneNSpeak-Linux-v$version-x86_64.AppImage"
ARCH=x86_64 "$tools/appimagetool" --appimage-extract-and-run --no-appstream --runtime-file "$tools/runtime" "$app" "$out"
chmod +x "$out"

if [[ $test == 1 ]]; then
  report="$root/build/selftest.json"; rm -f "$report"
  run=(); [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] || run=(xvfb-run -a)
  code=0
  CNS_HOME="$root/build/selftest-home" timeout "${CNS_SELFTEST_SECONDS:-300}" "${run[@]}" "$out" --appimage-extract-and-run --selftest "$report" || code=$?
  cat "$report" 2>/dev/null || true
  [[ $code == 0 ]] || { echo "The built app failed its self-test (code $code)" >&2; exit 1; }
fi
echo "Done: $out ($(du -m "$out" | cut -f1) MB)"
