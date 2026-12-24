<#
.SYNOPSIS
  Builds the Oudex installer: installer_out\Oudex_Setup_<version>.exe

.DESCRIPTION
  1. Writes the version of the manifest (app.version) into app\version.py and Oudex.iss.
  2. Builds the program with PyInstaller, in dist\Oudex.
  3. Builds the installer with Inno Setup 6, and shows its SHA-256 for the update manifest.

  When manifest.private.json exists it is shipped too, and the name of the installer ends with
  "_interne": it holds private addresses, do not publish it.

  Nothing is downloaded unless -InstallTools is given.

.PARAMETER Python
  The interpreter to use. By default the first one that has every package, among
  .venv_qt, .venv, "py -3" and "python".

.PARAMETER InstallTools
  First install or update PyInstaller and the packages of requirements_qt.txt with pip.

.PARAMETER WithDatabase
  Also ship storage\trade_manager.db and storage\Archives, as the data of new installations.
  Such an installer is named "_interne" as well: it holds the data.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -NoProfile -File .\build_installer.ps1
#>
[CmdletBinding()]
param(
  [string]$ProjectRoot,
  [string]$Python,
  [switch]$InstallTools,
  [switch]$WithDatabase
)

$ErrorActionPreference = 'Stop'
if (-not $ProjectRoot) { $ProjectRoot = $PSScriptRoot }   # still empty in the param block of Windows PowerShell
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).ProviderPath
$IssPath = Join-Path $ProjectRoot 'Oudex.iss'
$PublicManifest = Join-Path $ProjectRoot 'manifest.json'
$PrivateManifest = Join-Path $ProjectRoot 'manifest.private.json'

function Write-Utf8([string]$Path, [string]$Content) {
  [System.IO.File]::WriteAllText($Path, $Content, (New-Object System.Text.UTF8Encoding $false))
}

# --- Python -----------------------------------------------------------------
function Invoke-Quietly([string]$Exe, [string[]]$Arguments) {
  # Windows PowerShell turns the error output of a program into an error of the script.
  $previous = $ErrorActionPreference
  $ErrorActionPreference = 'SilentlyContinue'
  try { $output = & $Exe @Arguments 2>$null } finally { $ErrorActionPreference = $previous }
  if ($LASTEXITCODE -eq 0) { return $output }
}

function Get-PythonCandidates {
  if ($Python) { return $Python }
  foreach ($folder in '.venv_qt', '.venv') {
    $exe = Join-Path $ProjectRoot "$folder\Scripts\python.exe"
    if (Test-Path -LiteralPath $exe) { $exe }
  }
  $whoAmI = 'import sys; print(sys.executable)'
  if (Get-Command py -ErrorAction SilentlyContinue) { Invoke-Quietly 'py' @('-3', '-c', $whoAmI) }
  if (Get-Command python -ErrorAction SilentlyContinue) { Invoke-Quietly 'python' @('-c', $whoAmI) }
}

function Find-Python {
  $recent = 'import sys; assert sys.version_info >= (3, 12); print(1)'
  $complete = "import sys, importlib.util as u; assert sys.version_info >= (3, 12); " +
    "assert all(u.find_spec(name) for name in 'PySide6 qfluentwidgets openpyxl pypdf cryptography PIL win32com PyInstaller'.split()); print(1)"
  foreach ($exe in @(Get-PythonCandidates)) {
    if ($InstallTools) {
      if (-not (Invoke-Quietly $exe @('-c', $recent))) { continue }
      & $exe -m pip install --upgrade pyinstaller -r (Join-Path $ProjectRoot 'requirements_qt.txt') | Out-Host
      if ($LASTEXITCODE -ne 0) { throw "pip could not install the packages in $exe" }
    }
    if (Invoke-Quietly $exe @('-c', $complete)) { return $exe }
  }
  throw 'No Python 3.12 or later has PyInstaller and the packages of requirements_qt.txt. Run this script again with -InstallTools to download them.'
}

# --- Version ----------------------------------------------------------------
function Get-ManifestVersion([string]$Path) {
  $version = [string](Get-Content -Raw -Encoding UTF8 -LiteralPath $Path | ConvertFrom-Json).app.version
  if ($version -notmatch '^\d+\.\d+\.\d+$') { throw "app.version of $Path is not a version such as 4.5.0: '$version'" }
  return $version
}

function Sync-Version {
  $version = Get-ManifestVersion $PublicManifest
  if (Test-Path -LiteralPath $PrivateManifest) {
    $private = Get-ManifestVersion $PrivateManifest
    if ($private -ne $version) { throw "app.version is $version in manifest.json but $private in manifest.private.json" }
  }
  Write-Utf8 (Join-Path $ProjectRoot 'app\version.py') "__version__ = `"$version`"`nAPP_VERSION = `"$version`"`n"

  $iss = [System.IO.File]::ReadAllText($IssPath)
  $line = New-Object Text.RegularExpressions.Regex '(?m)^(#define AppVersion )"[^"]*"'
  if ($line.Matches($iss).Count -ne 1) { throw "$IssPath must have one line: #define AppVersion `"...`"" }
  Write-Utf8 $IssPath $line.Replace($iss, ('${1}"' + $version + '"'))
  return $version
}

# --- Program ----------------------------------------------------------------
function Build-Program([string]$Exe) {
  $files = [ordered]@{
    $PublicManifest                                            = '.'
    (Join-Path $ProjectRoot 'Oudex.ico')                       = '.'
    (Join-Path $ProjectRoot 'templates')                       = 'templates'
    (Join-Path $ProjectRoot 'app\qt_ui\assets')                = 'app\qt_ui\assets'
  }
  foreach ($language in 'EN', 'FR', 'AR') { $files[(Join-Path $ProjectRoot "docs\Oudex_User_Guide_$language.pdf")] = 'docs' }
  if (Test-Path -LiteralPath $PrivateManifest) { $files[$PrivateManifest] = '.' }
  if ($WithDatabase) {
    $files[(Join-Path $ProjectRoot 'storage\trade_manager.db')] = 'storage'
    $archives = Join-Path $ProjectRoot 'storage\Archives'
    if (Test-Path -LiteralPath $archives) { $files[$archives] = 'storage\Archives' }
  }
  $arguments = @('--noconfirm', '--clean', '--noconsole', '--name', 'Oudex', '--icon', (Join-Path $ProjectRoot 'Oudex.ico'))
  foreach ($path in $files.Keys) {
    if (-not (Test-Path -LiteralPath $path)) { throw "Missing: $path" }
    $arguments += '--add-data', "$path;$($files[$path])"
  }
  # Optional helpers of other packages. Without this, the result would depend on what this computer has.
  foreach ($module in 'tkinter', 'numpy', 'lxml', 'pywin', 'win32ui', 'arabic_reshaper', 'bidi', 'fontTools') {
    $arguments += '--exclude-module', $module
  }

  Push-Location $ProjectRoot
  try {
    & $Exe -m PyInstaller @arguments (Join-Path $ProjectRoot 'main_qt.py') | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
  }
  finally { Pop-Location }
}

# --- Installer --------------------------------------------------------------
function Build-Installer([string]$Name) {
  $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
  if (-not $iscc) { throw 'Inno Setup 6 was not found. Install it from https://jrsoftware.org/isinfo.php' }
  $internal = @(if ($Name.EndsWith('_interne')) { '/DInternal' })
  & $iscc /Qp "/F$Name" @internal $IssPath | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }
  return Join-Path $ProjectRoot "installer_out\$Name.exe"
}

$exe = Find-Python
Write-Host "Python: $exe"
$version = Sync-Version
$name = "Oudex_Setup_$version"
if ((Test-Path -LiteralPath $PrivateManifest) -or $WithDatabase) { $name += '_interne' }
Write-Host "Version: $version, installer: $name.exe"

Build-Program $exe
$setup = Build-Installer $name
Write-Host ''
Write-Host "Installer: $setup"
# Not Get-FileHash: it is missing when this script is started from PowerShell 7.
$bytes = [System.Security.Cryptography.SHA256]::Create().ComputeHash([System.IO.File]::ReadAllBytes($setup))
Write-Host "SHA-256:   $(-join ($bytes | ForEach-Object { $_.ToString('X2') }))"
if ($name.EndsWith('_interne')) { Write-Warning 'This installer holds private addresses or data: do not publish it.' }
