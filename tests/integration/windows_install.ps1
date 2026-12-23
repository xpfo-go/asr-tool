# Exercise the generated PowerShell installer against local artifacts in a disposable Windows job.
param([string]$Artifacts, [string]$Version)
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_OS -ne 'Windows' -or $env:GITHUB_ACTIONS -ne 'true') {
    throw 'Run this test in an isolated Windows Actions job.'
}
$fixtures = (Resolve-Path $Artifacts).Path
$workRoot = Join-Path $env:RUNNER_TEMP ([guid]::NewGuid().ToString())
$null = New-Item -ItemType Directory -Path $workRoot
$env:CLAUDE_CONFIG_DIR = Join-Path $workRoot '.claude'
$env:CODEX_HOME = Join-Path $workRoot '.codex'
$originalPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$processPath = $env:Path
function Invoke-WebRequest {
    param([switch]$UseBasicParsing, [string]$Uri, [string]$OutFile)
    Copy-Item -LiteralPath (Join-Path $fixtures ([IO.Path]::GetFileName($Uri))) -Destination $OutFile
}

try {
    $source = Get-Content -Raw (Join-Path $fixtures 'install.ps1')
    $null = [scriptblock]::Create($source)
    $install = [scriptblock]::Create($source.Replace('$HOME', '$workRoot'))
    $cli = Join-Path $workRoot '.local/share/asr-tool/cli/asr-tool.exe'
    $hermes = Join-Path $workRoot '.hermes'
    $null = New-Item -ItemType Directory -Path $hermes
    & $install
    if (!(Test-Path (Join-Path $hermes 'skills/asr-tool/SKILL.md'))) { throw 'Hermes was not detected' }
    if (Test-Path $env:CLAUDE_CONFIG_DIR) { throw 'Created missing Claude config during auto install' }
    foreach ($attempt in 1,2) {
        & $install -Client Both
        if ((& $cli --version) -ne "asr-tool $Version") { throw 'Installed version mismatch' }
        foreach ($client in @($env:CODEX_HOME, $env:CLAUDE_CONFIG_DIR)) {
            if (!(Test-Path (Join-Path $client 'skills/asr-tool/SKILL.md'))) { throw 'Missing Skill' }
        }
    }
    $env:ASR_OFFLINE = "1"
    $env:HF_HUB_CACHE = Join-Path $workRoot "empty-hub"
    $env:XDG_CACHE_HOME = Join-Path $workRoot "empty-cache"
    & $install -Client Both -SkipModels
    try {
        & $install -Client Both -DownloadModels
        throw "Setup unexpectedly succeeded with an empty offline cache"
    } catch {
        if ($_.Exception.Message -notlike "*Retry model setup*") { throw }
    }
    if ((& $cli --version) -ne "asr-tool $Version") { throw "Failed setup removed the CLI" }
    & $install -Uninstall
    if (Test-Path $cli) { throw 'Uninstall left the managed executable behind' }
    foreach ($client in @($env:CODEX_HOME, $env:CLAUDE_CONFIG_DIR, $hermes)) {
        if (Test-Path (Join-Path $client 'skills/asr-tool/SKILL.md')) { throw 'Uninstall left a managed Skill' }
    }
} finally {
    [Environment]::SetEnvironmentVariable('Path', $originalPath, 'User')
    $env:Path = $processPath
    Remove-Item -LiteralPath $workRoot -Recurse -Force
}
