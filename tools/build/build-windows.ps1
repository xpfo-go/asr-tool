# build-windows.ps1 — Windows 构建脚本 (PowerShell 7+)
# 用法: .\tools\build\build-windows.ps1

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$BuildDir = python (Join-Path $ProjectRoot "tools/dev") path
$ReleaseRoot = if ($env:ASR_RELEASE_HOME) { $env:ASR_RELEASE_HOME } else { Join-Path $HOME "Developer/asr-tool-releases" }
$InstallDir = Join-Path $ReleaseRoot "windows-x86_64"

function info($msg) { Write-Host "[INFO] $msg" }
function error($msg) { Write-Host "[ERROR] $msg" -ForegroundColor Red }

# 检查依赖
if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) {
    error "缺少 cmake，请先安装: choco install cmake"
    exit 1
}

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    error "缺少 ffmpeg，请先安装: choco install ffmpeg"
    exit 1
}

info "开始构建 asr-tool..."

# 检查 CUDA
$CUDA_FLAG = "-DASR_ENABLE_CUDA=OFF"
try {
    $nvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($nvidiaSmi) {
        $output = & nvidia-smi -L 2>$null
        if ($LASTEXITCODE -eq 0) {
            info "检测到 NVIDIA GPU，将启用 CUDA 加速"
            $CUDA_FLAG = "-DASR_ENABLE_CUDA=ON"
        }
    }
} catch {
    info "未检测到 NVIDIA GPU，将使用 CPU 模式"
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

cmake -S $ProjectRoot -B $BuildDir -DCMAKE_BUILD_TYPE=Release $CUDA_FLAG
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
cmake --build $BuildDir --config Release -j (Get-CimInstance Win32_ComputerSystem).NumberOfLogicalProcessors
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

cmake --install $BuildDir --config Release --prefix $InstallDir
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
info "构建完成: $InstallDir\bin\asr-tool.exe"
