. "$PSScriptRoot\windows-common.ps1"
Assert-Windows
if (-not (Test-Path -LiteralPath $Python)) { throw 'Run Windows installation first.' }
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
Push-Location $AppRoot
try {
    Invoke-Checked $Python @('-m', 'voxpull.desktop_shortcut', '--project-root', $RepoRoot)
} finally { Pop-Location }
