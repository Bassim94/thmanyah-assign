<#
.SYNOPSIS
    Creates a GPT volume formatted as NTFS or ReFS with 64 KB clusters.

.DESCRIPTION
    Target: Windows Server 2022, elevated PowerShell 5.1 or later.

    -VhdPath creates an expandable virtual disk, so a volume larger than 1 TB can
    be demonstrated without paying for a disk that size. The virtual disk does not
    reattach after a reboot; use Mount-DiskImage.

    -DiskNumber uses a real disk instead. Only RAW (uninitialised) disks are accepted.

    Rollback for a virtual disk: Dismount-DiskImage, then delete the .vhdx file.

.EXAMPLE
    .\New-LargeVolume.ps1 -VhdPath C:\Lab\ntfs.vhdx -FileSystem NTFS -DriveLetter N -WhatIf

.EXAMPLE
    .\New-LargeVolume.ps1 -VhdPath C:\Lab\refs.vhdx -FileSystem ReFS -DriveLetter R
#>
#Requires -RunAsAdministrator
[CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High', DefaultParameterSetName = 'Vhd')]
param(
    [Parameter(Mandatory, ParameterSetName = 'Vhd')]
    [ValidatePattern('^[A-Za-z]:\\[^"]+\.vhdx$')]
    [string]$VhdPath,

    [Parameter(ParameterSetName = 'Vhd')]
    [ValidateRange(1, 65536)]
    [int]$SizeGB = 2048,

    [Parameter(Mandatory, ParameterSetName = 'Disk')]
    [ValidateRange(1, 1024)]
    [int]$DiskNumber,

    [Parameter(Mandatory)]
    [ValidateSet('NTFS', 'ReFS')]
    [string]$FileSystem,

    [Parameter(Mandatory)]
    [ValidatePattern('^[D-Zd-z]$')]
    [string]$DriveLetter
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (Get-PSDrive -Name $DriveLetter -ErrorAction SilentlyContinue) {
    throw "Drive letter $DriveLetter is already in use."
}

if ($PSCmdlet.ParameterSetName -eq 'Vhd') {
    if (Test-Path -LiteralPath $VhdPath) { throw "$VhdPath already exists." }
    $target = "$VhdPath ($SizeGB GB, expandable)"
}
else {
    $disk = Get-Disk -Number $DiskNumber
    if ($disk.PartitionStyle -ne 'RAW') {
        throw "Disk $DiskNumber is $($disk.PartitionStyle), not RAW. Refusing to touch it."
    }
    $target = "disk $DiskNumber ($($disk.FriendlyName), $([math]::Round($disk.Size / 1GB)) GB)"
}

if (-not $PSCmdlet.ShouldProcess($target, "Create and format as $FileSystem on ${DriveLetter}:")) { return }

if ($PSCmdlet.ParameterSetName -eq 'Vhd') {
    New-Item -ItemType Directory -Path (Split-Path $VhdPath) -Force | Out-Null

    # diskpart is used because New-VHD needs the Hyper-V module.
    $commands = New-TemporaryFile
    try {
        "create vdisk file=""$VhdPath"" maximum=$($SizeGB * 1024) type=expandable" |
            Set-Content -LiteralPath $commands -Encoding Ascii
        $output = diskpart.exe /s $commands
        if ($LASTEXITCODE -ne 0) { throw "diskpart failed: $($output -join ' ')" }
    }
    finally {
        Remove-Item -LiteralPath $commands -Confirm:$false
    }

    Mount-DiskImage -ImagePath $VhdPath | Out-Null
    $DiskNumber = (Get-DiskImage -ImagePath $VhdPath).Number
}

Set-Disk -Number $DiskNumber -IsOffline $false
Set-Disk -Number $DiskNumber -IsReadOnly $false
Initialize-Disk -Number $DiskNumber -PartitionStyle GPT -Confirm:$false
New-Partition -DiskNumber $DiskNumber -UseMaximumSize -DriveLetter $DriveLetter | Out-Null
Format-Volume -DriveLetter $DriveLetter -FileSystem $FileSystem -AllocationUnitSize 65536 `
    -NewFileSystemLabel "Media-$FileSystem" -Confirm:$false | Out-Null

Get-Volume -DriveLetter $DriveLetter |
    Format-List DriveLetter, FileSystem, FileSystemLabel, AllocationUnitSize, Size, SizeRemaining, HealthStatus
