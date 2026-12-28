#!/bin/bash
# What the Build workflow does, done here first: run it before starting that workflow (each run on main replaces the release).
#   tools/check_build.sh            the last commit, from a clean copy
# macOS: tests in a Python without the Mac models, then the signed .dmg. Windows and Linux: their tests with the system pretended,
# the program packed with PyInstaller and every page of it opened in a browser without a window.
# Only GitHub can check: the .exe and the .AppImage themselves, their windows, and speech on a real Windows and Linux.
set -uo pipefail
cd "$(dirname "$0")/.."
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "There are uncommitted changes: they would not be checked."; exit 1; }
cache="$HOME/Library/Caches/cns-check"; work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
mkdir -p "$cache" "$work/src"; git archive HEAD | tar -x -C "$work/src"
[ -x "$cache/ci/bin/python" ] || { uv venv -q --python 3.11 "$cache/ci" && uv pip install -q --python "$cache/ci/bin/python" num2words numpy scipy \
  && uv pip install -q --python "$cache/ci/bin/python" --no-deps ukrainian-word-stress marisa-trie; } || exit 1
[ -x "$cache/app/bin/python" ] || uv venv -q --python 3.12 "$cache/app" || exit 1
uv pip install -q --python "$cache/app/bin/python" -r desktop/requirements-app.txt || exit 1
cd "$work/src"
part() {  # name, seconds, command…: runs in the background, writes its log and exit code
  local name="$1" limit="$2"; shift 2
  ( perl -e 'alarm shift; exec @ARGV' "$limit" "$@" > "$work/$name.log" 2>&1; echo $? > "$work/$name.code" ) &
}
names=(); half() { ls tests/test_*.py | grep -v test_objc | awk "NR%2==$1" | sed 's|/|.|;s|\.py||'; }
part mac-tests-1 600 "$cache/ci/bin/python" -m unittest $(half 1); part mac-tests-2 600 "$cache/ci/bin/python" -m unittest $(half 0)
part mac-tests-3 600 "$cache/ci/bin/python" -m unittest tests.test_objc
part desktop-tests 180 "$cache/app/bin/python" tools/desktop_tests.py 150
wait
part mac-dmg 600 env CI=1 INSTALL_DIR="$work/app" ./build.sh --dmg; wait
names=(mac-tests-1 mac-tests-2 mac-tests-3 desktop-tests mac-dmg)
[ -n "$(ls dist/*.dmg 2>/dev/null)" ] && hdiutil verify -quiet dist/*.dmg && codesign --verify --deep "$work/app/Clone'n'Speak.app" || echo 1 > "$work/mac-dmg.code"
part desktop-pack 300 "$cache/app/bin/python" -m PyInstaller --noconfirm --clean --log-level ERROR --distpath "$work/pack" --workpath "$work/pyi" desktop/clonenspeak.spec; wait
export KREAL_BROWSER="${KREAL_BROWSER:-$(node ~/claude-skills/tools/browser_path.mjs)}"
part desktop-pages 90 "${PAGES_PYTHON:-$HOME/claude-skills/deps/py/bin/python}" tools/desktop_pages.py "$work/pack/clonenspeak/clonenspeak"; wait
names+=(desktop-pack desktop-pages)
bad=0
for n in "${names[@]}"; do
  if [ "$(cat "$work/$n.code" 2>/dev/null)" = 0 ]; then echo "ok  $n  $(grep -hE '^(Ran|OK)' "$work/$n.log" | tr '\n' ' ')"
  else bad=1; echo "BAD $n"; grep -hE '^(FAIL|ERROR|[A-Za-z]*Error)|Timeout|error:' "$work/$n.log" | head -12; tail -5 "$work/$n.log"; fi
done
exit $bad
