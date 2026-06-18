$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

param(
    [switch]$SkipFrontendInstall
)

$projectRoot = Split-Path -Parent $PSCommandPath
$frontendDir = Join-Path $projectRoot 'frontend'
$pythonExe = Join-Path $projectRoot 'venv\Scripts\python.exe'
$packageJson = Join-Path $frontendDir 'package.json'
$nodeModulesDir = Join-Path $frontendDir 'node_modules'
$electronDir = Join-Path $nodeModulesDir 'electron'

function Assert-Exists {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,
        [Parameter(Mandatory = $true)]
        [string]$Message
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        throw $Message
    }
}

Assert-Exists -Path $frontendDir -Message "No se encontro la carpeta frontend."
Assert-Exists -Path $packageJson -Message "No se encontro frontend\package.json."
Assert-Exists -Path $pythonExe -Message "No se encontro venv\Scripts\python.exe. Crea el entorno virtual antes de iniciar la app."

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "No se encontro npm en PATH. Instala Node.js antes de iniciar FluentBridge."
}

if ((-not (Test-Path -LiteralPath $nodeModulesDir)) -or (-not (Test-Path -LiteralPath $electronDir))) {
    if ($SkipFrontendInstall) {
        throw "Faltan dependencias del frontend y se indico -SkipFrontendInstall."
    }

    Write-Host "Instalando dependencias del frontend..." -ForegroundColor Cyan
    Push-Location $frontendDir
    try {
        npm install
    } finally {
        Pop-Location
    }
}

Write-Host "Iniciando FluentBridge..." -ForegroundColor Green
Write-Host "Electron levantara el backend de Python automaticamente." -ForegroundColor DarkGray

Push-Location $frontendDir
try {
    npm start
} finally {
    Pop-Location
}
