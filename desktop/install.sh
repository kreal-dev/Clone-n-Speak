#!/usr/bin/env bash
# Installs Clone'n'Speak for the current Linux user: its own Python environment (nothing global changes) and a menu entry.
# Run it again to update or repair.
#   desktop/install.sh            NVIDIA card: CUDA build, else processor
#   desktop/install.sh --cpu      force the processor build
#   RUNTIME=DIR desktop/install.sh   where to put the environment (default ~/.local/share/clonenspeak/runtime)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
runtime="${RUNTIME:-$data/clonenspeak/runtime}"
index=cpu
if [[ "${1:-}" != "--cpu" ]] && command -v nvidia-smi >/dev/null; then index=cu128; fi

uv="$(command -v uv || true)"
if [[ -z "$uv" ]]; then
  uv="$HOME/.local/bin/uv"
  if [[ ! -x "$uv" ]]; then echo "==> uv (the Python installer from astral.sh)"; curl -LsSf https://astral.sh/uv/install.sh | sh; fi
fi
python="$runtime/bin/python"
[[ -x "$python" ]] || "$uv" venv "$runtime" --python 3.12
echo "==> PyTorch ($index)"
"$uv" pip install --python "$python" torch==2.8.0 torchaudio==2.8.0 --index-url "https://download.pytorch.org/whl/$index"
echo "==> Libraries"
"$uv" pip install --python "$python" -r "$here/requirements.txt"
"$uv" pip install --python "$python" --no-deps -r "$here/requirements-nodeps.txt"
echo "==> Check"
"$python" "$here/engine/worker_torch.py" --once hello

mkdir -p "$data/applications"
cat > "$data/applications/clonenspeak.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Clone'n'Speak
Comment=Voice cloning and speech on this computer
Exec="$python" "$here/app/main.py"
Icon=$here/ui/icon.png
Categories=AudioVideo;Audio;
Terminal=false
EOF
if ! ldconfig -p 2>/dev/null | grep -q libportaudio; then
  echo "The microphone needs PortAudio: sudo apt install libportaudio2   (Fedora: portaudio, Arch: portaudio)"
fi
echo "Done. Clone'n'Speak is in the applications menu; the models are downloaded from its Setup page."
