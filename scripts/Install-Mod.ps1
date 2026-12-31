param([string]$GameDirectory = '', [switch]$RemoveStart, [string]$SteamDirectory = '')
trap {
    Write-Host "Not installed: $($_.Exception.Message)"
    Write-Host 'Fix that and run this again.'
    exit 1
}
. (Join-Path $PSScriptRoot 'Find-Game.ps1')
$ErrorActionPreference = 'Stop'
try { $GameDirectory = Find-MistriMultiGame $GameDirectory } catch {
    Write-Host 'The game was not found. In Steam: right-click Fields of Mistria > Manage > Browse local files, and copy that folder path.'
    $GameDirectory = "$(Read-Host 'Paste it here and press Enter')".Trim().Trim('"')
    if (-not $GameDirectory) { throw 'No game folder was given.' }
}
if (-not (Test-Path -LiteralPath $GameDirectory)) { throw "There is no folder $GameDirectory" }
$GameDirectory = (Resolve-Path -LiteralPath $GameDirectory).ProviderPath
function Get-MistriMultiStart([string]$Directory) {
    $taskFile = Join-Path $Directory 'version.dll'
    if (-not (Test-Path -LiteralPath $taskFile)) { return 'none' }
    if (Test-Path -LiteralPath $taskFile -PathType Container) { return 'other' }
    $taskBytes = [IO.File]::ReadAllBytes($taskFile)
    if ($taskBytes.Length -eq 0) { return 'ours' }
    $taskText = [Text.Encoding]::GetEncoding(28591).GetString($taskBytes).Replace([string][char]0, '')
    if ($taskText.Contains('mistrimulti-folder.txt')) { return 'ours' }
    return 'other'
}
function Get-MistriMultiSteamLines([string]$Directory) {
    $taskFolders = @()
    foreach ($taskUser in @(Get-ChildItem -LiteralPath (Join-Path $Directory 'userdata') -ErrorAction SilentlyContinue)) {
        $taskConfig = Join-Path $taskUser.FullName 'config\localconfig.vdf'
        if (-not (Test-Path -LiteralPath $taskConfig)) { continue }
        $taskText = [IO.File]::ReadAllText($taskConfig)
        foreach ($taskMatch in [regex]::Matches($taskText, '"LaunchOptions"\s+"((?:[^"\\]|\\.)*)"')) {
            $taskLine = $taskMatch.Groups[1].Value -replace '\\(.)', '$1'
            if ($taskLine -match '(?:"([^"]+)|(\S+))\\MistriMultiLauncher\.exe') { $taskFolders += "$($Matches[1])$($Matches[2])" }
        }
    }
    return @($taskFolders | Select-Object -Unique)
}
if (-not (Test-Path -LiteralPath (Join-Path $GameDirectory 'Maybe.toml'))) { throw 'That is not the folder of Fields of Mistria.' }
if (Get-Process -Name FieldsOfMistria -ErrorAction SilentlyContinue) { throw 'Fields of Mistria is open. Close the game first.' }
if ($RemoveStart) {
    if ((Get-MistriMultiStart $GameDirectory) -eq 'ours') { Remove-Item -LiteralPath (Join-Path $GameDirectory 'version.dll') -Force }
    $taskNote = Join-Path $GameDirectory 'mistrimulti-folder.txt'
    if (Test-Path -LiteralPath $taskNote) { Remove-Item -LiteralPath $taskNote -Force }
    Write-Host 'Multiplayer no longer starts by itself.'
    return
}
$taskProjectRoot = Split-Path -Parent $PSScriptRoot
$taskSource = Join-Path $taskProjectRoot 'mod\mistrimulti'
$taskMods = Join-Path $GameDirectory 'mods'
$taskDestination = Join-Path $taskMods 'mistrimulti'
New-Item -ItemType Directory -Path $taskMods -Force | Out-Null
function Get-MistriMultiVersion([string]$Folder) {
    $taskManifest = Join-Path $Folder 'manifest.toml'
    if (-not (Test-Path -LiteralPath $taskManifest)) { return [version]'0.0.0.0' }
    if ((Get-Content -LiteralPath $taskManifest -Raw) -match '(?m)^version = "(\d+)\.(\d+)\.(\d+)') { return [version]"$($Matches[1]).$($Matches[2]).$($Matches[3])" }
    return [version]'0.0.0.0'
}
if (Test-Path -LiteralPath (Join-Path $taskDestination 'manifest.toml')) {
    $taskExisting = Get-Content -LiteralPath (Join-Path $taskDestination 'manifest.toml') -Raw
    if ($taskExisting -notmatch 'name = "Mistria?Multi"' -or $taskExisting -notmatch 'requires_hooks = .*game.save_guard') { throw 'Another mod already occupies the destination.' }
}
$taskOlder = (Get-MistriMultiVersion $taskDestination) -gt (Get-MistriMultiVersion $taskSource)
if ($taskOlder) {
    Write-Host 'The game already has a newer MistriaMulti, so the mod files stay as they are.'
} else {
    New-Item -ItemType Directory -Path $taskDestination -Force | Out-Null
    Get-ChildItem -LiteralPath $taskSource | Copy-Item -Destination $taskDestination -Recurse -Force
    Get-ChildItem -LiteralPath (Join-Path $taskDestination 'gml') -Filter '*.gml' | Where-Object {
        -not (Test-Path -LiteralPath (Join-Path (Join-Path $taskSource 'gml') $_.Name))
    } | Remove-Item -Force
    foreach ($taskNotice in @('LICENSE','CONTACT.md')) {
        Copy-Item -LiteralPath (Join-Path $taskProjectRoot $taskNotice) -Destination $taskDestination -Force
    }
    Write-Host "Copied MistriaMulti to $taskDestination"
}
try {
    if (Test-Path -LiteralPath (Join-Path $taskProjectRoot 'mistrimulti-start.dll')) {
        $taskState = Get-MistriMultiStart $GameDirectory
        if ($taskState -eq 'other') {
            Write-Host 'Another mod uses version.dll, so multiplayer cannot start by itself. Use the Steam setup in HOW-TO-PLAY.txt.'
        } else {
            [IO.File]::WriteAllText((Join-Path $GameDirectory 'mistrimulti-folder.txt'), $taskProjectRoot, [Text.Encoding]::Unicode)
            $taskNew = Join-Path $GameDirectory 'version.dll.new'
            Copy-Item -LiteralPath (Join-Path $taskProjectRoot 'mistrimulti-start.dll') -Destination $taskNew -Force
            Move-Item -LiteralPath $taskNew -Destination (Join-Path $GameDirectory 'version.dll') -Force
            Write-Host 'Multiplayer now starts together with the game.'
            if ($taskProjectRoot.Length -gt 230) { Write-Host 'This folder has a very long name. If Multiplayer says offline, move it somewhere shorter and run this again.' }
        }
    } else {
        Write-Host 'mistrimulti-start.dll is missing, so multiplayer cannot start by itself. Unzip the download again, or use the Steam setup in HOW-TO-PLAY.txt.'
    }
} catch {
    Write-Host "Could not set up the automatic start: $($_.Exception.Message)"
    Write-Host 'Try again, or use the Steam setup in HOW-TO-PLAY.txt.'
}
foreach ($taskProgram in @('MistriMultiLauncher.exe','mistrimulti-helper.exe','mistrimulti-steam-id.exe')) {
    if (-not (Test-Path -LiteralPath (Join-Path $taskProjectRoot $taskProgram))) {
        Write-Host "IMPORTANT: $taskProgram is missing, so multiplayer will not work. Did your antivirus remove it? Allow it there, then unzip the download again."
    }
}
try {
    if (-not $SteamDirectory) { $SteamDirectory = (Get-ItemProperty -LiteralPath 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath }
    if ($SteamDirectory -and -not $taskOlder) {
        foreach ($taskFolder in (Get-MistriMultiSteamLines $SteamDirectory)) {
            if ($taskFolder.Replace('/', '\').TrimEnd('\') -eq $taskProjectRoot.TrimEnd('\')) { continue }
            if (Test-Path -LiteralPath (Join-Path $taskFolder 'MistriMultiLauncher.exe')) {
                foreach ($taskProgram in @('MistriMulti.exe','MistriMultiLauncher.exe','mistrimulti-helper.exe','mistrimulti-steam-id.exe','mistrimulti-start.dll')) {
                    if (-not (Test-Path -LiteralPath (Join-Path $taskProjectRoot $taskProgram))) { continue }
                    Copy-Item -LiteralPath (Join-Path $taskProjectRoot $taskProgram) -Destination $taskFolder -Force
                }
                Write-Host "Steam still starts multiplayer from $taskFolder, so the programs there were updated too."
                Write-Host 'Before you delete that folder, empty the box in Steam: right-click Fields of Mistria > Properties > General > Launch Options.'
            } else {
                Write-Host 'IMPORTANT: Steam still has an old start line, and the game will not start with it.'
                Write-Host 'Empty the box in Steam: right-click Fields of Mistria > Properties > General > Launch Options.'
            }
        }
    }
} catch {
    Write-Host "Could not update the old MistriaMulti folder: $($_.Exception.Message)"
    Write-Host 'Empty the box in Steam: right-click Fields of Mistria > Properties > General > Launch Options.'
}
Write-Host 'Now open MOMI, check that MistriaMulti is ticked, and click Install.'
Write-Host 'No MOMI yet? Get it here: https://github.com/Garethp/Mods-of-Mistria-Installer/releases'
