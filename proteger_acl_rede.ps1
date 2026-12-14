# Aplica DACL restritiva na pasta de rede do Vortech Sites.
# SID apenas (sem nomes em ingles). SetNamedSecurityInfo so na DACL.
param(
    [Parameter(Mandatory = $true)]
    [string]$Pasta
)

$ErrorActionPreference = "Continue"
if (-not (Test-Path -LiteralPath $Pasta)) {
    Write-Output "ACL_ERRO pasta inexistente"
    exit 1
}

if (-not ("Win32Acl" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class Win32Acl {
    public const uint DACL_SECURITY_INFORMATION = 0x00000004;
    public const uint PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000;
    public const int SE_FILE_OBJECT = 1;
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern uint SetNamedSecurityInfo(string pObjectName, int ObjectType, uint SecurityInfo, IntPtr psidOwner, IntPtr psidGroup, IntPtr pDacl, IntPtr pSacl);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool ConvertStringSecurityDescriptorToSecurityDescriptor(string StringSecurityDescriptor, uint StringSDRevision, out IntPtr SecurityDescriptor, IntPtr SecurityDescriptorSize);
    [DllImport("advapi32.dll", SetLastError = true)]
    public static extern bool GetSecurityDescriptorDacl(IntPtr pSecurityDescriptor, out bool lpbDaclPresent, out IntPtr pDacl, out bool lpbDaclDefaulted);
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern IntPtr LocalFree(IntPtr hMem);
}
"@
}

function Get-OwnerSid {
    param([string]$Path)
    $probe = Join-Path $Path "_acl_probe.tmp"
    try {
        "probe" | Set-Content -LiteralPath $probe -Encoding ASCII
        $acl = Get-Acl -LiteralPath $probe
        return $acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value
    } finally {
        if (Test-Path -LiteralPath $probe) {
            Remove-Item -LiteralPath $probe -Force -ErrorAction SilentlyContinue
        }
    }
}

function Get-SidsFromSave {
    param([string]$Path)
    $tmp = Join-Path $env:TEMP ("vortech_acl_" + [guid]::NewGuid().ToString("N") + ".txt")
    $sids = New-Object System.Collections.Generic.List[string]
    try {
        & icacls.exe $Path /save $tmp /C | Out-Null
        if (Test-Path -LiteralPath $tmp) {
            $text = Get-Content -LiteralPath $tmp -Encoding Unicode -Raw
            [regex]::Matches($text, "S-1-5-21-[0-9-]+") | ForEach-Object {
                if (-not $sids.Contains($_.Value)) { $sids.Add($_.Value) }
            }
        }
    } finally {
        if (Test-Path -LiteralPath $tmp) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        }
    }
    return $sids
}

function Test-AdminOrWorldSid {
    param([string]$Sid)
    if ($Sid -eq "S-1-1-0") { return $true }
    if ($Sid -eq "S-1-5-11") { return $true }
    if ($Sid -eq "S-1-5-18") { return $true }
    if ($Sid -eq "S-1-5-32-544") { return $true }
    if ($Sid -eq "S-1-5-32-545") { return $true }
    if ($Sid -eq "S-1-5-32-546") { return $true }
    if ($Sid -match "-500$") { return $true }
    if ($Sid -match "-512$") { return $true }
    if ($Sid -match "-519$") { return $true }
    return $false
}

function New-DirSddl {
    param([string]$Owner, [string[]]$Readers)
    $aces = New-Object System.Collections.Generic.List[string]
    [void]$aces.Add("(A;OICI;FA;;;$Owner)")
    [void]$aces.Add("(A;OICI;FA;;;S-1-5-18)")
    # Codigo: Usuarios autenticados so RX (nao Full Control / nao delete do app).
    [void]$aces.Add("(A;OICI;0x1200a9;;;S-1-5-11)")
    foreach ($sid in $Readers) {
        if ([string]::IsNullOrWhiteSpace($sid)) { continue }
        if ($sid -eq $Owner) { continue }
        if ($sid -eq "S-1-5-11") { continue }
        if (Test-AdminOrWorldSid -Sid $sid) { continue }
        [void]$aces.Add("(A;OICI;0x1200a9;;;$sid)")
    }
    return "D:P" + ($aces -join "")
}

function New-FileSddl {
    param([string]$Owner, [string[]]$Readers)
    $aces = New-Object System.Collections.Generic.List[string]
    [void]$aces.Add("(A;;FA;;;$Owner)")
    [void]$aces.Add("(A;;FA;;;S-1-5-18)")
    [void]$aces.Add("(A;;0x1200a9;;;S-1-5-11)")
    foreach ($sid in $Readers) {
        if ([string]::IsNullOrWhiteSpace($sid)) { continue }
        if ($sid -eq $Owner) { continue }
        if ($sid -eq "S-1-5-11") { continue }
        if (Test-AdminOrWorldSid -Sid $sid) { continue }
        [void]$aces.Add("(A;;0x1200a9;;;$sid)")
    }
    return "D:P" + ($aces -join "")
}

function New-DataDirSddl {
    param([string]$Owner, [string[]]$Readers)
    # data\: Modify (0x1301BF) — SQLite precisa criar journal/-wal. Nao e Full Control.
    $aces = New-Object System.Collections.Generic.List[string]
    [void]$aces.Add("(A;OICI;FA;;;$Owner)")
    [void]$aces.Add("(A;OICI;FA;;;S-1-5-18)")
    [void]$aces.Add("(A;OICI;0x1301BF;;;S-1-5-11)")
    foreach ($sid in $Readers) {
        if ([string]::IsNullOrWhiteSpace($sid)) { continue }
        if ($sid -eq $Owner) { continue }
        if ($sid -eq "S-1-5-11") { continue }
        if (Test-AdminOrWorldSid -Sid $sid) { continue }
        [void]$aces.Add("(A;OICI;0x1301BF;;;$sid)")
    }
    return "D:P" + ($aces -join "")
}

function New-DataFileSddl {
    param([string]$Owner, [string[]]$Readers)
    $aces = New-Object System.Collections.Generic.List[string]
    [void]$aces.Add("(A;;FA;;;$Owner)")
    [void]$aces.Add("(A;;FA;;;S-1-5-18)")
    [void]$aces.Add("(A;;0x1301BF;;;S-1-5-11)")
    foreach ($sid in $Readers) {
        if ([string]::IsNullOrWhiteSpace($sid)) { continue }
        if ($sid -eq $Owner) { continue }
        if ($sid -eq "S-1-5-11") { continue }
        if (Test-AdminOrWorldSid -Sid $sid) { continue }
        [void]$aces.Add("(A;;0x1301BF;;;$sid)")
    }
    return "D:P" + ($aces -join "")
}

function Set-DaclSddl {
    param([string]$Path, [string]$Sddl)
    $psd = [IntPtr]::Zero
    $ok = [Win32Acl]::ConvertStringSecurityDescriptorToSecurityDescriptor($Sddl, 1, [ref]$psd, [IntPtr]::Zero)
    if (-not $ok) { return [uint32]87 }
    $present = $false
    $dacl = [IntPtr]::Zero
    $def = $false
    [void][Win32Acl]::GetSecurityDescriptorDacl($psd, [ref]$present, [ref]$dacl, [ref]$def)
    $si = [Win32Acl]::DACL_SECURITY_INFORMATION -bor [Win32Acl]::PROTECTED_DACL_SECURITY_INFORMATION
    $rc = [Win32Acl]::SetNamedSecurityInfo($Path, [Win32Acl]::SE_FILE_OBJECT, $si, [IntPtr]::Zero, [IntPtr]::Zero, $dacl, [IntPtr]::Zero)
    [void][Win32Acl]::LocalFree($psd)
    return $rc
}

function Get-SavedDacl {
    param([string]$Path)
    $save = Join-Path $env:TEMP ("vortech_acl_chk_" + [guid]::NewGuid().ToString("N") + ".txt")
    try {
        & icacls.exe $Path /save $save /C | Out-Null
        if (-not (Test-Path -LiteralPath $save)) { return "" }
        $lines = Get-Content -LiteralPath $save -Encoding Unicode
        if ($lines.Count -ge 2) { return [string]$lines[1] }
        return ""
    } finally {
        if (Test-Path -LiteralPath $save) {
            Remove-Item -LiteralPath $save -Force -ErrorAction SilentlyContinue
        }
    }
}

function Test-DaclRestrita {
    param([string]$Dacl, [string]$Owner)
    if ([string]::IsNullOrWhiteSpace($Dacl)) { return $false }
    if ($Dacl -notmatch [regex]::Escape($Owner)) { return $false }
    if ($Dacl -notmatch ";FA;;;$Owner") { return $false }
    if ($Dacl -match ";FA;;;WD") { return $false }
    if ($Dacl -match ";FA;;;S-1-1-0") { return $false }
    if ($Dacl -match ";FA;;;S-1-5-11") { return $false }
    $matches = [regex]::Matches($Dacl, "\(A;[^;]*;FA;;;(S-1-5-21-[0-9-]+)\)")
    foreach ($m in $matches) {
        if ($m.Groups[1].Value -ne $Owner) { return $false }
    }
    return $true
}

$owner = Get-OwnerSid -Path $Pasta
if ([string]::IsNullOrWhiteSpace($owner)) {
    Write-Output "ACL_ERRO dono nao identificado"
    exit 1
}

$readers = New-Object System.Collections.Generic.List[string]
foreach ($sid in @(Get-SidsFromSave -Path $Pasta)) {
    if (-not [string]::IsNullOrWhiteSpace($sid) -and -not $readers.Contains($sid)) {
        [void]$readers.Add($sid)
    }
}
$fallback = @(
    "S-1-5-21-3892635142-75194699-2916321444-1001",
    "S-1-5-21-3892635142-75194699-2916321444-1201",
    "S-1-5-21-3892635142-75194699-2916321444-3000",
    "S-1-5-21-3892635142-75194699-2916321444-3004",
    "S-1-5-21-3892635142-75194699-2916321444-3019",
    "S-1-5-21-3892635142-75194699-2916321444-3028",
    "S-1-5-21-3892635142-75194699-2916321444-3046",
    "S-1-5-21-3892635142-75194699-2916321444-3142",
    "S-1-5-21-3892635142-75194699-2916321444-3144",
    "S-1-5-21-3892635142-75194699-2916321444-3150"
)
foreach ($sid in $fallback) {
    if (-not $readers.Contains($sid)) { [void]$readers.Add($sid) }
}

$readerArr = $readers.ToArray()
$sddlDir = New-DirSddl -Owner $owner -Readers $readerArr
$sddlFile = New-FileSddl -Owner $owner -Readers $readerArr
$sddlDataDir = New-DataDirSddl -Owner $owner -Readers $readerArr
$sddlDataFile = New-DataFileSddl -Owner $owner -Readers $readerArr
$dataRoot = Join-Path $Pasta "data"
if (-not (Test-Path -LiteralPath $dataRoot)) {
    New-Item -ItemType Directory -Path $dataRoot | Out-Null
}

function Test-IsDataPath {
    param([string]$Path)
    if ($Path -eq $dataRoot) { return $true }
    $pref = $dataRoot.TrimEnd("\", "/") + [IO.Path]::DirectorySeparatorChar
    if ($Path.StartsWith($pref, [StringComparison]::OrdinalIgnoreCase)) { return $true }
    return $false
}

$rcRoot = Set-DaclSddl -Path $Pasta -Sddl $sddlDir
if ($rcRoot -ne 0) {
    Write-Output "ACL_ERRO SetNamedSecurityInfo=$rcRoot"
    exit 1
}

$okc = 0
$fail = 0
Get-ChildItem -LiteralPath $Pasta -Recurse -Force -ErrorAction SilentlyContinue | ForEach-Object {
    $ehData = Test-IsDataPath -Path $_.FullName
    if ($_.PSIsContainer) {
        $sddl = if ($ehData) { $sddlDataDir } else { $sddlDir }
        $r = Set-DaclSddl -Path $_.FullName -Sddl $sddl
    } else {
        $sddl = if ($ehData) { $sddlDataFile } else { $sddlFile }
        $r = Set-DaclSddl -Path $_.FullName -Sddl $sddl
    }
    if ($r -eq 0) { $okc++ } else { $fail++ }
}

$final = Get-SavedDacl -Path $Pasta
if (-not (Test-DaclRestrita -Dacl $final -Owner $owner)) {
    Write-Output "ACL_ERRO dacl nao restrita apos aplicar"
    Write-Output "ACL_SDDL $final"
    exit 1
}

Write-Output "ACL_OK owner=$owner root=$rcRoot filhos_ok=$okc filhos_falha=$fail data_modify=S-1-5-11"
Write-Output "ACL_SDDL $final"
exit 0
