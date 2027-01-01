# Puts an "Items List" shortcut on the current user's Desktop.
# Run from the project folder, or from the folder that contains ItemsList.exe:
#   powershell -ExecutionPolicy Bypass -File make-shortcut.ps1

$ErrorActionPreference = "Stop"

$here = $PSScriptRoot
if (-not $here) {
    $here = Split-Path -Parent $MyInvocation.MyCommand.Path
}

$candidates = @(
    (Join-Path $here "ItemsList.exe"),
    (Join-Path $here "dist\ItemsList\ItemsList.exe")
)

$exe = $null
foreach ($candidate in $candidates) {
    if (Test-Path -LiteralPath $candidate) {
        $exe = (Resolve-Path -LiteralPath $candidate).Path
        break
    }
}

if (-not $exe) {
    Write-Host "Could not find ItemsList.exe."
    Write-Host "Run build-windows.bat first, or put this script in the same folder as ItemsList.exe."
    exit 1
}

$desktop = [Environment]::GetFolderPath("Desktop")
if (-not $desktop) {
    Write-Host "Could not find the current user's Desktop folder."
    exit 1
}

$linkPath = Join-Path $desktop "Items List.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = Split-Path -Parent $exe
$shortcut.WindowStyle = 1
$shortcut.Description = "Items List"
$shortcut.Save()

Write-Host "Shortcut saved to:"
Write-Host $linkPath
Write-Host "It opens:"
Write-Host $exe
