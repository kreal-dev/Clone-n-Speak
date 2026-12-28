# The Windows and Linux app

The interface, voices and tasks of the Mac app on PyTorch. What it does and how to install
it: [the main README](../README.md). This page is for running it from the source and changing it.

## Run without building

```bash
uv venv build/app-env --python 3.12
uv pip install --python build/app-env -r desktop/requirements-app.txt
build/app-env/bin/python desktop/app/main.py            # Windows: build\app-env\Scripts\python
#   --browser   the same interface in the default browser
#   --server    only the server
```

Its Setup page installs the engines, exactly as in the built app. An environment you already have works too: set `CNS_RUNTIME` to its
folder. `CNS_HOME` moves the whole profile, for example for tests.

## Layout

| Folder | What |
|---|---|
| `app/main.py` | the window (pywebview: WebView2 on Windows, Qt on Linux) and a server on 127.0.0.1 with a key made at start |
| `app/actions.py`, `studio.py` | everything the page can ask for: `op_<group>_<what>` answers `call('<group>.<what>')` |
| `app/runtime.py` | the engines' own Python environment: installs it with uv, starts every child process |
| `app/jobs.py`, `models.py`, `store.py` | tasks and the engine process, models and downloads, voices, settings and history |
| `app/localapi.py`, `bridge.py`, `plugins.py` | the local API, the Cloudflare tunnel, plugins |
| `engine/worker_torch.py` | imports `Sources/worker.py` and replaces what touches MLX, so text, style, scoring and accent logic stay shared with the Mac |
| `engine/vox_engine.py`, `vox_train.py` | VoxCPM2 on PyTorch: speech and LoRA training. What it shares with the Mac is in `Sources/cns_vox.py`, `cns_subtitles.py`, `cns_dataset.py`; the Mac's own half is `cns_vox_mlx.py`, `cns_vox_train.py` |
| `engine/pro.py` | RVC, Seed-VC, stems and YouTube: the Mac modules (`Sources/cns_rvc.py`, `cns_train.py`…) with what is macOS in them replaced |
| `engine/realtime.py` | the live voice: microphone, model and output in one process |
| `ui/` | plain HTML, CSS and JavaScript, no build step; colors and Russian come from `Resources/`, new strings from `ui/ru.json` |
| `clonenspeak.spec`, `build.ps1`, `build.sh` | the .exe and the AppImage |

Data: `%LOCALAPPDATA%\CloneNSpeak` or `~/.local/share/clonenspeak`; recordings in *Music/Clone'n'Speak*.

## Tests

`python -m unittest tests.test_desktop` needs the packages of `requirements-app.txt`, no models and no engine.
`desktop/tools/engine_check.py` installs the engine into a temporary folder with the app's own installer and starts it.
`build.ps1 -Test` and `build.sh --test` open the finished app and visit every page.
