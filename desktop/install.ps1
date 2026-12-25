<#
Installs Clone'n'Speak for the current Windows user: its own Python environment (nothing global changes), then a
Start menu and a desktop shortcut. Run it again to update or repair.

    powershell -ExecutionPolicy Bypass -File desktop\install.ps1            NVIDIA card: CUDA build, else processor
    ... -Cpu            force the processor build
    ... -Runtime DIR    where to put the environment (default %LOCALAPPDATA%\CloneNSpeak\runtime)
    ... -NoShortcuts    environment only
#>
param([switch]$Cpu, [string]$Runtime = "$env:LOCALAPPDATA\CloneNSpeak\runtime", [switch]$NoShortcuts)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Invoke-Step([string]$What, [scriptblock]$Do) {
    Write-Host "==> $What"
    & $Do
    if ($LASTEXITCODE) { throw "$What failed (code $LASTEXITCODE)" }
}

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {
    $uv = "$env:USERPROFILE\.local\bin\uv.exe"
    if (-not (Test-Path $uv)) {
        Write-Host '==> uv (the Python installer from astral.sh)'
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    }
}
$gpu = -not $Cpu -and [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
$index = if ($gpu) { 'cu128' } else { 'cpu' }
$python = Join-Path $Runtime 'Scripts\python.exe'

if (-not (Test-Path $python)) { Invoke-Step 'Python 3.12' { & $uv venv $Runtime --python 3.12 } }
Invoke-Step "PyTorch ($index)" { & $uv pip install --python $python torch==2.8.0 torchaudio==2.8.0 --index-url "https://download.pytorch.org/whl/$index" }
Invoke-Step 'Libraries' { & $uv pip install --python $python -r "$here\requirements.txt" }
Invoke-Step 'Speech engines' { & $uv pip install --python $python --no-deps -r "$here\requirements-nodeps.txt" }
Invoke-Step 'Check' { & $python "$here\engine\worker_torch.py" --once hello }

if (-not $NoShortcuts) {
    $shell = New-Object -ComObject WScript.Shell
    foreach ($dir in [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) {
        $s = $shell.CreateShortcut((Join-Path $dir "Clone'n'Speak.lnk"))
        $s.TargetPath = Join-Path $Runtime 'Scripts\pythonw.exe'
        $s.Arguments = "`"$here\app\main.py`""
        $s.WorkingDirectory = $here
        $s.IconLocation = "$here\ui\icon.ico"
        $s.Save()
    }
    Write-Host "Done. Clone'n'Speak is in the Start menu and on the desktop; the models are downloaded from its Setup page."
} else { Write-Host "Done. Start it with: `"$python`" `"$here\app\main.py`"" }
