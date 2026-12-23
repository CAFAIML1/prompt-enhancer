# Builds standalone dist\Prompt Enhancer.exe with embedded icon, seeds %APPDATA% config, creates shortcuts, and launches it.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

$python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $python) {
    throw "Python 3 not found. Install Python 3 from python.org (check 'Add to PATH')."
}

$hasPyInstaller = & $python -c "import importlib.util; print(int(importlib.util.find_spec('PyInstaller') is not None))"
if ($hasPyInstaller.Trim() -ne "1") {
    Write-Host "Installing PyInstaller..."
    & $python -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "Failed to install PyInstaller." }
}

$env:QT_QPA_PLATFORM = "offscreen"
& $python (Join-Path $dir "scripts\build_icon.py")
if ($LASTEXITCODE -ne 0) { throw "Failed to generate icon.ico." }
Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue

$exePath = Join-Path $dir "dist\Prompt Enhancer.exe"

# Stop running instances (graceful IPC first, then best-effort Stop-Process)
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
if (Test-Path $exePath) {
    Start-Process -FilePath $exePath -ArgumentList "--quit" -Wait -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 400
}
& $python (Join-Path $dir "app.pyw") --quit 2>$null | Out-Null
Start-Sleep -Milliseconds 400
$ErrorActionPreference = $prevEAP

Get-Process -Name "Prompt Enhancer" -ErrorAction SilentlyContinue | ForEach-Object {
    try { Stop-Process -Id $_.Id -Force -ErrorAction Stop; Write-Host "Stopped Prompt Enhancer PID $($_.Id)." }
    catch { Write-Warning "Could not stop PID $($_.Id)." }
}
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*prompt_enhancer.pyw*" -or $_.CommandLine -like "*app.pyw*" } |
    ForEach-Object {
        try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; Write-Host "Stopped pythonw PID $($_.ProcessId)." }
        catch { Write-Warning "Could not stop pythonw PID $($_.ProcessId)." }
    }

Write-Host "Building standalone executable..."
& $python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name "Prompt Enhancer" `
    --icon "assets\icon.ico" `
    --exclude-module PySide6.QtWebEngineCore `
    --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtWebEngineQuick `
    --exclude-module PySide6.QtQml `
    --exclude-module PySide6.QtQuick `
    --exclude-module PySide6.Qt3DCore `
    --exclude-module PySide6.QtMultimedia `
    --exclude-module PySide6.QtSql `
    --exclude-module PySide6.QtPdf `
    --exclude-module tkinter `
    --exclude-module pygments `
    --exclude-module numpy `
    --exclude-module PIL `
    app.pyw

if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
if (-not (Test-Path $exePath)) { throw "Expected executable not found at $exePath" }

# Seed %APPDATA%\Prompt Enhancer\config.json from local config.json if missing (preserves API key)
$srcCfg = Join-Path $dir "config.json"
$dstCfgDir = Join-Path $env:APPDATA "Prompt Enhancer"
$dstCfg = Join-Path $dstCfgDir "config.json"
if ((Test-Path $srcCfg) -and -not (Test-Path $dstCfg)) {
    New-Item -ItemType Directory -Path $dstCfgDir -Force | Out-Null
    Copy-Item -Path $srcCfg -Destination $dstCfg -Force
    Write-Host "Seeded config at $dstCfg"
}

$shell = New-Object -ComObject WScript.Shell
$distDir = Join-Path $dir "dist"

$shortcuts = @(
    @{ Path = (Join-Path ([Environment]::GetFolderPath("Desktop")) "Prompt Enhancer.lnk"); Args = "" },
    @{ Path = (Join-Path ([Environment]::GetFolderPath("Programs")) "Prompt Enhancer.lnk"); Args = "" },
    @{ Path = (Join-Path ([Environment]::GetFolderPath("Startup")) "Prompt Enhancer.lnk"); Args = "--minimized" }
)

foreach ($sc in $shortcuts) {
    $lnk = $shell.CreateShortcut($sc.Path)
    $lnk.TargetPath = $exePath
    $lnk.Arguments = $sc.Args
    $lnk.WorkingDirectory = $distDir
    $lnk.IconLocation = "$exePath,0"
    $lnk.Description = "Prompt Enhancer"
    $lnk.Save()
    Write-Host "Shortcut created: $($sc.Path)"
}

$sizeMB = [math]::Round((Get-Item $exePath).Length / 1MB, 1)
Write-Host "Build complete: $exePath ($sizeMB MB)"

Start-Process -FilePath $exePath -WorkingDirectory $distDir
Write-Host "Prompt Enhancer.exe launched."
