# Stops Prompt Enhancer (.exe and pythonw) and removes Desktop, Startup, and Start Menu shortcuts.
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $dir "app.pyw"
$exePath = Join-Path $dir "dist\Prompt Enhancer.exe"

if (Test-Path $exePath) {
    Start-Process -FilePath $exePath -ArgumentList "--quit" -Wait -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 400
}

$python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if ($python -and (Test-Path $script)) {
    & $python $script --quit 2>$null | Out-Null
    Start-Sleep -Milliseconds 400
}

Get-Process -Name "Prompt Enhancer" -ErrorAction SilentlyContinue | ForEach-Object {
    try { Stop-Process -Id $_.Id -Force -ErrorAction Stop; Write-Host "Stopped Prompt Enhancer PID $($_.Id)." }
    catch { Write-Warning "Could not stop PID $($_.Id)." }
}

Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*prompt_enhancer.pyw*" -or $_.CommandLine -like "*app.pyw*" } |
    ForEach-Object {
        try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; Write-Host "Stopped pythonw PID $($_.ProcessId)." }
        catch { Write-Warning "Could not stop PID $($_.ProcessId) (may be running as administrator)." }
    }

$shortcuts = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Prompt Enhancer.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Startup")) "Prompt Enhancer.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Prompt Enhancer.lnk")
)
foreach ($lnk in $shortcuts) {
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "Removed shortcut: $lnk" }
}
