$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$OutputRoot = Join-Path $ProjectRoot "dist"
$Stage = Join-Path $OutputRoot "SetadScope-Portable"
$Runtime = Join-Path $Stage "runtime"
$SitePackages = Join-Path $Runtime "Lib\site-packages"

$pythonCommand = Get-Command python -ErrorAction Stop
$PythonVersion = (& python -c "import sys; print('.'.join(map(str, sys.version_info[:3])))").Trim()
if ($LASTEXITCODE -ne 0 -or $PythonVersion -notmatch '^3\.12\.\d+$') {
    throw "Build requires 64-bit Python 3.12. Detected: $PythonVersion"
}
$PythonBits = (& python -c "import struct; print(struct.calcsize('P') * 8)").Trim()
if ($PythonBits -ne "64") {
    throw "Build requires 64-bit Python. Detected: $PythonBits-bit."
}

Get-Command npm -ErrorAction Stop | Out-Null

Write-Host "Building React frontend..."
Push-Location (Join-Path $ProjectRoot "frontend")
try {
    npm ci
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
}
finally {
    Pop-Location
}

if (Test-Path $Stage) {
    Remove-Item $Stage -Recurse -Force
}
New-Item -ItemType Directory -Path $Runtime -Force | Out-Null
New-Item -ItemType Directory -Path $SitePackages -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Stage "frontend_dist") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Stage "data") -Force | Out-Null

# Python 3.12.10 is the final Python 3.12 release that provides an official
# Windows embeddable package. Later 3.12 security releases are source-only.
# The embeddable runtime and build interpreter share the stable CPython 3.12 ABI.
$EmbeddedRuntimeVersion = "3.12.10"
$RuntimeZip = Join-Path $env:TEMP "setadscope-python-embed-$EmbeddedRuntimeVersion.zip"
$RuntimeUrl = "https://www.python.org/ftp/python/$EmbeddedRuntimeVersion/python-$EmbeddedRuntimeVersion-embed-amd64.zip"
Write-Host "Build interpreter: Python $PythonVersion"
Write-Host "Downloading official Python $EmbeddedRuntimeVersion embeddable runtime..."
Invoke-WebRequest -Uri $RuntimeUrl -OutFile $RuntimeZip
Expand-Archive -Path $RuntimeZip -DestinationPath $Runtime -Force

Write-Host "Installing backend dependencies into the bundled runtime..."
& python -m pip install --disable-pip-version-check --no-compile --target $SitePackages -r (Join-Path $ProjectRoot "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Installing backend dependencies failed." }

Write-Host "Copying application files..."
Copy-Item -Path (Join-Path $ProjectRoot "backend") -Destination (Join-Path $Stage "backend") -Recurse -Force
Copy-Item -Path (Join-Path $ProjectRoot "src") -Destination (Join-Path $Stage "src") -Recurse -Force
Copy-Item -Path (Join-Path $ProjectRoot "frontend\dist\*") -Destination (Join-Path $Stage "frontend_dist") -Recurse -Force
Copy-Item -Path (Join-Path $ProjectRoot "Start-SetadScope.bat") -Destination $Stage -Force
Copy-Item -Path (Join-Path $ProjectRoot "PORTABLE_README.md") -Destination $Stage -Force

$PythonPathFile = Join-Path $Runtime "python312._pth"
@"
python312.zip
.
Lib\site-packages
..\backend
..\src
import site
"@ | Set-Content -Path $PythonPathFile -Encoding Ascii

$ZipOutput = Join-Path $OutputRoot "SetadScope-Portable.zip"
if (Test-Path $ZipOutput) {
    Remove-Item $ZipOutput -Force
}
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $ZipOutput -CompressionLevel Optimal

Write-Host ""
Write-Host "Portable package created successfully:"
Write-Host "Folder: $Stage"
Write-Host "ZIP:    $ZipOutput"
