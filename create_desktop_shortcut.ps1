$ErrorActionPreference = 'Stop'
$ws = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath('Desktop')
if ([string]::IsNullOrWhiteSpace($desktop)) {
    $desktop = Join-Path $env:USERPROFILE 'Desktop'
}
$lnkPath = Join-Path $desktop 'CBSE Class 10 Paper Generator.lnk'
$projectDir = $PSScriptRoot
$s = $ws.CreateShortcut($lnkPath)
$s.TargetPath = Join-Path $projectDir 'start_app.bat'
$s.WorkingDirectory = $projectDir
$s.Description = 'Launch CBSE Class 10 Math Standard & Science Paper Generator'
$s.IconLocation = 'C:\Windows\System32\shell32.dll,21'
$s.Save()
if (-not (Test-Path $lnkPath)) {
    throw "Failed to create shortcut at $lnkPath"
}
Write-Output "Created shortcut: $lnkPath"
