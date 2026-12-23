# Installs Prompt Enhancer v2: installs PySide6 if needed, creates Startup + Start Menu shortcuts, and launches it.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $dir "app.pyw"
$iconPath = Join-Path $dir "assets\icon.ico"

$python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
$pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $python -or -not $pythonw) {
    throw "Python 3 not found. Install Python 3 from python.org (check 'Add to PATH')."
}

$hasPySide6 = & $python -c "import importlib.util; print(int(importlib.util.find_spec('PySide6') is not None))"
if ($hasPySide6.Trim() -ne "1") {
    Write-Host "Installing PySide6..."
    & $python -m pip install -r (Join-Path $dir "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Failed to install PySide6." }
}

# Gracefully ask any running v2 instance to quit
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $python $script --quit 2>$null | Out-Null
Start-Sleep -Milliseconds 400
$ErrorActionPreference = $prevEAP

# Stop any remaining matching pythonw processes (best-effort; elevated ones need manual Quit)
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*prompt_enhancer.pyw*" -or $_.CommandLine -like "*app.pyw*" } |
    ForEach-Object {
        try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; Write-Host "Stopped PID $($_.ProcessId)." }
        catch { Write-Warning "Could not stop PID $($_.ProcessId) (may be running as administrator)." }
    }

$shell = New-Object -ComObject WScript.Shell

# Startup shortcut (starts minimized in tray)
$startup = [Environment]::GetFolderPath("Startup")
$startupLnk = Join-Path $startup "Prompt Enhancer.lnk"
$s1 = $shell.CreateShortcut($startupLnk)
$s1.TargetPath = $pythonw
$s1.Arguments = "`"$script`" --minimized"
$s1.WorkingDirectory = $dir
$s1.Description = "Prompt Enhancer"
if (Test-Path $iconPath) { $s1.IconLocation = $iconPath }
$s1.Save()
Write-Host "Startup shortcut created: $startupLnk"

# Start Menu shortcut (opens window directly)
$programs = [Environment]::GetFolderPath("Programs")
$menuLnk = Join-Path $programs "Prompt Enhancer.lnk"
$s2 = $shell.CreateShortcut($menuLnk)
$s2.TargetPath = $pythonw
$s2.Arguments = "`"$script`""
$s2.WorkingDirectory = $dir
$s2.Description = "Prompt Enhancer"
if (Test-Path $iconPath) { $s2.IconLocation = $iconPath }
$s2.Save()
Write-Host "Start Menu shortcut created: $menuLnk"

Start-Process -FilePath $pythonw -ArgumentList "`"$script`"" -WorkingDirectory $dir
Write-Host "Prompt Enhancer launched."
