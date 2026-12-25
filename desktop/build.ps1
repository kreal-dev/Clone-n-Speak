<#
Builds the Windows app: dist\CloneNSpeak-Windows-v<version>.exe, one file, nothing to install.

    powershell -ExecutionPolicy Bypass -File desktop\build.ps1           build
    ... -Test                                                            run the tests first, then open the built app and visit every page
Needs uv (https://docs.astral.sh/uv/). The version is the one in Sources\Info.plist.
#>
param([switch]$Test)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$venv = Join-Path $root 'build\app-env'
$py = Join-Path $venv 'Scripts\python.exe'
function Invoke-Step([string]$What, [scriptblock]$Do) {
    Write-Host "==> $What"
    & $Do
    if ($LASTEXITCODE) { throw "$What failed (code $LASTEXITCODE)" }
}
Push-Location $root
try {
    if (-not (Test-Path $py)) { Invoke-Step 'Python 3.12' { uv venv $venv --python 3.12 } }
    Invoke-Step 'Packages' { uv pip install --quiet --python $py -r desktop\requirements-app.txt }
    if ($Test) { Invoke-Step 'Tests' { & $py -m unittest tests.test_desktop } }
    Invoke-Step 'Build' { & $py -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build\pyinstaller desktop\clonenspeak.spec }
    $exe = Get-ChildItem dist\CloneNSpeak-Windows-*.exe | Sort-Object LastWriteTime | Select-Object -Last 1
    if ($Test) {
        $report = Join-Path $root 'build\selftest.json'
        Remove-Item $report -ErrorAction SilentlyContinue
        $env:CNS_HOME = Join-Path $root 'build\selftest-home'
        $p = Start-Process $exe.FullName -ArgumentList '--selftest', "`"$report`"" -PassThru
        if (-not $p.WaitForExit(180000)) { $p.Kill(); throw 'The built app did not finish its self-test' }
        Remove-Item Env:\CNS_HOME
        if (Test-Path $report) { Get-Content $report -Encoding UTF8 }
        if ($p.ExitCode) { throw "The built app failed its self-test (code $($p.ExitCode))" }
    }
    Write-Host ("Done: {0} ({1:N0} MB)" -f $exe.FullName, ($exe.Length / 1MB))
} finally { Pop-Location }
