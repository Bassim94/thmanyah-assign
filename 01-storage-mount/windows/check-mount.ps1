# Probe the mapped Linux share and publish the result as Prometheus metrics.
# Windows counterpart of linux/check-mount.sh. Runs as a startup task.
param(
    [string]$Path = 'Z:\',
    [string]$Output = 'C:\Program Files\windows_exporter\textfile_inputs\storage_mount.prom',
    [int]$IntervalSeconds = 15,
    [int]$TimeoutMilliseconds = 8000,
    [switch]$Once
)

# Runs separately, because a call to a dead server can block for a long time.
$test = {
    param($Path)
    $result = @{ up = 0; writable = 0; size = 0; avail = 0 }
    try {
        [void][IO.Directory]::GetFileSystemEntries($Path)
        $drive = New-Object IO.DriveInfo $Path
        $result.size = $drive.TotalSize
        $result.avail = $drive.AvailableFreeSpace
        $result.up = 1
        $probe = Join-Path $Path 'windows-probe.tmp'
        [IO.File]::WriteAllText($probe, 'ok')
        [IO.File]::Delete($probe)
        $result.writable = 1
    } catch { }
    $result
}

$pending = $null
while ($true) {
    if (-not $pending) {
        $shell = [powershell]::Create()
        [void]$shell.AddScript($test).AddArgument($Path)
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $pending = $shell.BeginInvoke()
    }
    $result = @{ up = 0; writable = 0; size = 0; avail = 0 }
    # Still blocked: report "down" and look at the same call again next time.
    if ($pending.AsyncWaitHandle.WaitOne($TimeoutMilliseconds)) {
        $result = $shell.EndInvoke($pending)[0]
        $shell.Dispose()
        $pending = $null
    }
    $seconds = $clock.Elapsed.TotalSeconds.ToString('0.000', [Globalization.CultureInfo]::InvariantCulture)
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $metrics = [ordered]@{
        storage_mount_up                           = $result.up
        storage_mount_writable                     = $result.writable
        storage_mount_probe_seconds                = $seconds
        storage_mount_size_bytes                   = $result.size
        storage_mount_avail_bytes                  = $result.avail
        storage_mount_last_check_timestamp_seconds = $now
    }
    $text = foreach ($name in $metrics.Keys) {
        "# TYPE $name gauge"
        "$name{direction=`"linux-to-windows`"} $($metrics[$name])"
    }
    try {
        [IO.File]::WriteAllText("$Output.tmp", ($text -join "`n") + "`n")
        Move-Item -Force "$Output.tmp" $Output -ErrorAction Stop
    } catch { }   # The exporter may be reading the file. The next round retries.
    if ($Once) { break }
    Start-Sleep -Seconds $IntervalSeconds
}
