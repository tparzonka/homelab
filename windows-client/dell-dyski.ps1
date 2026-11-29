# dell-dyski.ps1: pilnuje dysków sieciowych z Della (Y: Dell-Root, Z: Dell-Magazyn).
# Uruchamiane z Harmonogramu zadań („Dell - dyski sieciowe”): po zalogowaniu, wybudzeniu, podłączeniu sieci i co 10 min.
# Hasło NIE jest tu zapisane: net use bierze je z Menedżera poświadczeń (cmdkey, cel [DELL_LAN_IP]).
# Log: %LOCALAPPDATA%\dell-dyski.log
$ErrorActionPreference = 'Continue'
$server = '[DELL_LAN_IP]'
$user = '[PC_NAME]\[YOUR_USER]'     # ta sama nazwa dla obu dysków, inaczej Windows rzuca błąd 1219
$drives = [ordered]@{ 'Z:' = "\\$server\Dell-Magazyn"; 'Y:' = "\\$server\Dell-Root" }
$logFile = Join-Path $env:LOCALAPPDATA 'dell-dyski.log'

function Write-Log($msg) {
    $line = "{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $msg
    Add-Content -Path $logFile -Value $line -Encoding utf8
    if ((Get-Item $logFile).Length -gt 200KB) {   # proste przycinanie logu
        Get-Content $logFile -Tail 500 | Set-Content $logFile -Encoding utf8
    }
}

function Test-Port445 {
    $c = New-Object System.Net.Sockets.TcpClient
    try { return $c.ConnectAsync($server, 445).Wait(3000) -and $c.Connected } catch { return $false } finally { $c.Close() }
}

# Po wybudzeniu sieć wstaje chwilę: czekamy do ~60 s na serwer.
$up = $false
for ($i = 0; $i -lt 12; $i++) { if (Test-Port445) { $up = $true; break }; Start-Sleep 5 }
if (-not $up) { Write-Log "serwer $server niedostępny (port 445), pomijam"; exit 0 }

foreach ($letter in $drives.Keys) {
    $remote = $drives[$letter]
    $m = Get-SmbMapping -LocalPath $letter -ErrorAction SilentlyContinue
    if ($m -and $m.Status -eq 'OK' -and $m.RemotePath -eq $remote -and (Test-Path "$letter\")) { continue }

    $state = if ($m) { $m.Status } else { 'brak' }
    Write-Log "$letter ($remote) stan: $state, podłączam ponownie"
    cmd /c "net use $letter /delete /y" 2>&1 | Out-Null
    # 'echo.|' = pusty stdin: gdyby net use chciał hasło, nie zawiśnie, tylko zgłosi błąd
    $out = cmd /c "echo.| net use $letter $remote /user:$user /persistent:yes 2>&1"
    if ($LASTEXITCODE -eq 0 -and (Test-Path "$letter\")) {
        Write-Log "$letter OK"
    } else {
        Write-Log "$letter BŁĄD (kod $LASTEXITCODE): $(($out | Where-Object { $_ }) -join ' | ')"
    }
}
