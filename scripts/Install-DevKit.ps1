# Copies the testing-only dev kit mod (devkit/mistrimulti_devkit) into the game's mods folder. Not for players.
param([string]$Game = '')
$root = Split-Path -Parent $PSScriptRoot
if (-not $Game) {
    $steam = (Get-ItemProperty HKCU:\Software\Valve\Steam -ErrorAction SilentlyContinue).SteamPath
    $libs = @("$steam")
    $vdf = Join-Path "$steam" 'steamapps/libraryfolders.vdf'
    if (Test-Path $vdf) { $libs += (Select-String -Path $vdf -Pattern '"path"\s+"([^"]+)"' | ForEach-Object { $_.Matches[0].Groups[1].Value -replace '\\\\', '\' }) }
    foreach ($l in $libs) { $p = Join-Path $l 'steamapps\common\Fields of Mistria'; if (Test-Path (Join-Path $p 'Maybe.toml')) { $Game = $p; break } }
}
if (-not $Game) { Write-Host 'Fields of Mistria not found. Pass -Game <folder>.'; exit 1 }
$dst = Join-Path $Game 'mods\mistrimulti_devkit'
if (Test-Path $dst) { Remove-Item -Recurse -Force $dst }
Copy-Item -Recurse (Join-Path $root 'devkit\mistrimulti_devkit') $dst
Write-Host "Dev kit copied to $dst. In MOMI tick 'MistriaMulti DevKit' and press Install."
