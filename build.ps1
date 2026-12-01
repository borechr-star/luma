# Build Luma.exe with PyInstaller.
#   .\build.ps1            -> dist\Luma.exe
#   .\build.ps1 -Clean     -> wipe build\ and dist\ first

param(
    [switch]$Clean,
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $root
try {
    if ($Clean) {
        Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
    }
    Write-Host "==> PyInstaller"
    & $Python -m PyInstaller --noconfirm (Join-Path $root "Luma.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

    $exe = Join-Path $root "dist\Luma.exe"
    if (-not (Test-Path $exe)) { throw "missing $exe" }
    $size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
    Write-Host "==> dist\Luma.exe ($size MB)"

    $cli = Join-Path $root "dist\Luma-cli.exe"
    if (Test-Path $cli) {
        $cliSize = [math]::Round((Get-Item $cli).Length / 1MB, 1)
        Write-Host "==> dist\Luma-cli.exe ($cliSize MB)"
    }
}
finally {
    Pop-Location
}
