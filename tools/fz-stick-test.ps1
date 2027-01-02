<#
.SYNOPSIS
  One-Shot BootNext: start the FroodzOS 0.4 one-boot test on the test stick from Windows, hands-off, and come back to Windows.

.DESCRIPTION
  One-Shot BootNext means: start another system exactly ONCE (the firmware's BootNext on the way in, the stick menu's
  one-shot next_entry on the way back), never changing the normal boot order.
  The whole thing in one command:   OneShot -Yes -Then windows -Restart   (Setup + Run; the launcher
  'One-Shot BootNext.cmd' on the stick asks for confirmation and then runs exactly this).

  What it automates (nothing else):
    1. Setup   creates ONE firmware boot entry named 'FroodzOS test stick (one-shot)' that points at the stick's
               \EFI\BOOT\BOOTAA64.EFI. It is not added to the normal boot order. Needs -Yes.
    2. Run     writes a request file on the stick, sets the stick's one-shot menu entry (next_entry=fz_selftest when
               the menu has that entry, otherwise it is only cleared), and tells the firmware to start that entry ONCE
               on the next restart (BootNext / bootsequence). Needs -Yes.
               -Recovery adds the B3 recovery leg (opt-in, default off): after boot 2 (and the load) the stick restarts
               once into its text-console recovery entry, runs fz-04-recovery by itself and then ends as asked. The
               recovery entry still saves nothing; only the existing one-shot start is used for that restart.
               -Gate05 replaces the 10-minute load with the 0.5 long load gate fz-05-load (45 minutes by default,
               abort 95 C, charger required; -Minutes still sets 1-60 minutes) and implies -Load.
               -FanCompare (needs -Gate05) adds the fan comparison under load: each phase runs for -Minutes (2 to 15,
               default 6), first with firmware fan control and then with fz-fan-helper; it writes the request field
               fan_compare only when the switch is given, so older images keep accepting normal requests.
               -Android adds the fz-waydroid app-lifecycle check: boot 1 installs and launches the APKs listed in
               FroodzOS-addons\android-apks\apps.tsv on the stick, boot 2 re-checks them after the restart. It never
               downloads anything and never initialises Android; if images or APKs are missing the run records SKIP
               and cannot be PASS.
               -UpdateCycle runs the signed update cycle on the laptop alone (two updates in a row and one undone
               update, each with a restart: fz-update-cycle). It is refused with -Load, -Recovery, -Gate05,
               -FanCompare, -Android, -Full or -Extra. Before arming it checks that the stick's disk has partitions
               labelled FROODZ_B and FZ_UPDATES and, when FZ_UPDATES has a drive letter, that update-1 and update-2
               both hold manifest.json and manifest.sig; the request carries update_cycle only when it is given.
               -ProveWatchdog is a start of its own that stops feeding the hardware watchdog on purpose, to show whether
               it restarts the laptop; Report then prints PASS or FAIL. It cannot be combined with other tests.
               Every start that Run arms comes back to Windows by itself (FroodzOS fz-return): when no test runs for
               5 minutes, or after 100 minutes. Start -Entry (looking around by hand) is not marked that way.
               -Full is all of them in one word: -Load -Gate05 -Android -Recovery.
               -NewKernel is kept for old sticks (fz_selftest_next); on a new stick it is the normal self-test.
               -PreviousKernel selects fz_selftest_prev; both together are refused.
               -Extra runs small extra tests after boot 2 in the order given: fan (read-only fan status), fantest
               (bounded 20 s fan test at PWM 128 that returns control to the firmware), bluetooth (adapter present
               and a scan of at most 10 s, no pairing), audio (sound card and mixer controls, read-only; plays and
               records nothing), speakers (plays a quiet left/right tone and records it with the microphone; the
               recording stays in memory and is always deleted), firewall (temporary network namespace and veth
               prove incoming connections are refused while outgoing connections and ping still work; the firewall
               is never changed), keepguard (a private sparse image attached as a loop device is refused by
               fz-persist while the real partition in use is accepted; mkfs only touches the private image) or
               openfiles (runs fz-open-test --json with its own time limit). Values are fan, fantest, bluetooth,
               audio, speakers, firewall, keepguard and openfiles; each may be used once, and the request carries
               the field only when -Extra is used.
               Before anything is armed the stick must be complete (free space, charger, every file the requested
               parts need); the marker file that lets the stick keep logs is put back when it is missing. After
               arming, the request, the menu setting and the one-time start are read back. If anything is wrong the
               tool says what, takes everything back and does NOT restart.
               The stick then runs fz-04-all by itself (fz-04-autorun) and, with -Then windows, restarts into this
               Windows when it is done. The firmware uses up the one-time start at the first boot, so the request also
               allows the stick to set the one-time start once more (BootNext, for this entry only) before the restart
               in the middle of the test; -NoRearm leaves that out (the test then does not restart in the middle).
    3. Start   starts the stick ONCE and opens the menu entry given with -Entry by itself, without a request, so
               no automatic test runs; for interactive checks. Needs -Yes and -Entry (a menu number counted from 0,
               or an id such as fz_windows). -Restart works as for Run.
    4. Report  prints the one-boot summary the stick wrote.
    5. Cancel  withdraws the request and the one-shot start.
    6. Remove  deletes the firmware entry that Setup created (only that entry). Needs -Yes.
    7. Status  shows all of the above; changes nothing (except, like every action, giving the stick's partition a
               drive letter when Windows gave it none, as it does for the EFI system partition of a GPT stick).

  Safety:
    * The firmware's boot order is never changed. The one-shot start is consumed by the firmware at the next start,
      so after a hung test and a forced power-off the next start is Windows again.
    * Only the stick is written (a request file, the stick's grubenv). The internal disk and the Windows boot
      configuration store are not touched; only the firmware boot entry above is created, and only by Setup.
    * The stick must be exactly the test stick (label KESTREL_A64, Kingston DataTraveler 3.0 on USB, not dirty).
    * It restarts the computer only with -Restart, after a delay you can cancel with:  shutdown /a
    * -SignIn (with -Restart) uses Windows' own automatic restart sign-on (shutdown /g): back in Windows the last user is
      signed in and the screen is locked at once. No password is read, stored or removed by this tool. Windows keeps
      sign-in data on the internal disk until that next start, so leave it out on a computer that could be stolen.

  Needs an elevated PowerShell (bcdedit). Run from the repository folder, for example:
      .\tools\fz-stick-test.ps1 Status
      .\tools\fz-stick-test.ps1 OneShot -Yes -Then windows -Restart [-Full] or [-Load] [-Recovery] [-Gate05] [-Android] [-Extra fan,fantest,firewall,keepguard,openfiles] or [-UpdateCycle]   (Setup if needed + Run, in one go)
      .\tools\fz-stick-test.ps1 Setup -Yes
      .\tools\fz-stick-test.ps1 Run -Yes -Then windows -Restart
      .\tools\fz-stick-test.ps1 Start -Entry 2 -Yes -Restart   (one start of menu entry 2; no automatic test)
      .\tools\fz-stick-test.ps1 Report
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('Status', 'Setup', 'Run', 'OneShot', 'Start', 'Cancel', 'Report', 'Remove')]
    [string]$Action = 'Status',
    [switch]$Yes,
    [switch]$Load,
    [switch]$Recovery,
    [switch]$Gate05,
    [switch]$FanCompare,
    [switch]$Android,
    [switch]$UpdateCycle,
    [switch]$ProveWatchdog,
    [switch]$Full,
    [ValidateSet('fan', 'fantest', 'bluetooth', 'audio', 'speakers', 'firewall', 'keepguard', 'openfiles')]
    [string[]]$Extra,
    [ValidateRange(1, 60)]
    [double]$Minutes = 10,
    [ValidateSet('windows', 'poweroff', 'stay')]
    [string]$Then = 'windows',
    [switch]$Restart,
    [switch]$SignIn,
    [switch]$NoRearm,
    [switch]$NewKernel,
    [switch]$PreviousKernel,
    [string]$Entry,
    [ValidateRange(10, 600)]
    [int]$Delay = 30
)
$ErrorActionPreference = 'Stop'
$EntryName = 'FroodzOS test stick (one-shot)'
$StickLabel = 'KESTREL_A64'
$StickModel = 'Kingston DataTraveler 3.0'
$EntryPath = '\EFI\BOOT\BOOTAA64.EFI'
$SelftestId = 'fz_selftest'   # normal self-test (7.3.10 on a new stick, 7.3-rc3 on an old stick)
$OldNextSelftestId = 'fz_selftest_next'   # older sticks: the same test on the then-newer kernel
$PrevSelftestId = 'fz_selftest_prev'   # new sticks: the same test on the previous kernel
$GrubEnvSize = 1024
$GrubEnvHeader = "# GRUB Environment Block`n"
$MarkerName = 'KESTREL-LOG-TARGET'
$MarkerText = 'KESTREL_A64_USB_CAPTURE_V1'
$MinFreeBytes = 64MB
$WindowsTestFiles = '7z2606-arm64.exe', '7z2606-x64.exe', 'SumatraPDF-3.6.1-arm64-install.exe'
if ($NewKernel -and $PreviousKernel) { throw 'Refusing: -NewKernel and -PreviousKernel cannot be combined.' }
if ($Full) { $Load = $true; $Gate05 = $true; $Android = $true; $Recovery = $true }
if ($UpdateCycle -and ($Load -or $Recovery -or $Gate05 -or $FanCompare -or $Android -or $Full -or $PSBoundParameters.ContainsKey('Extra'))) { throw 'Refusing: -UpdateCycle cannot be combined with -Load, -Recovery, -Gate05, -FanCompare, -Android, -Full or -Extra.' }
if ($ProveWatchdog -and ($Load -or $Recovery -or $Gate05 -or $FanCompare -or $Android -or $Full -or $UpdateCycle -or $PSBoundParameters.ContainsKey('Extra'))) { throw 'Refusing: -ProveWatchdog is a start of its own and cannot be combined with other tests.' }
$Gate05Minutes = $Minutes
if ($Gate05 -and -not $PSBoundParameters.ContainsKey('Minutes')) { $Gate05Minutes = 45 }
if ($FanCompare -and -not $Gate05) { throw 'Refusing: -FanCompare needs -Gate05.' }
if ($FanCompare -and -not $PSBoundParameters.ContainsKey('Minutes')) { $Gate05Minutes = 6 }
if ($FanCompare -and ($Gate05Minutes -lt 2 -or $Gate05Minutes -gt 15)) { throw 'Refusing: -FanCompare needs -Minutes between 2 and 15.' }

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-Bcdedit {
    param([string[]]$Arguments)
    $out = & bcdedit.exe @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) { throw ("bcdedit {0} failed: {1}" -f ($Arguments -join ' '), (($out | Out-String).Trim())) }
    return ($out | Out-String)
}

function Invoke-Quiet {
    # exit code of a command that may fail without harm: with 'Stop', Windows PowerShell turns its error text into a
    # terminating error (Cancel ended at 'no shutdown was in progress' and left the stick armed)
    param([scriptblock]$Command)
    $ErrorActionPreference = 'Continue'
    & $Command 2>&1 | Out-Null
    return $LASTEXITCODE
}

function Get-TestStick {
    # GPT sticks: Windows gives the EFI system partition no drive letter, so the volume is found by label first
    $vols = @(Get-Volume | Where-Object { $_.FileSystemLabel -eq $StickLabel })
    if ($vols.Count -ne 1) { throw "Expected exactly one volume labelled $StickLabel, found $($vols.Count). Plug in the test stick only." }
    $vol = $vols[0]
    if ($vol.DriveLetter) {
        $part = Get-Partition -DriveLetter $vol.DriveLetter
    } else {
        $part = @(Get-Partition | Where-Object { $_.AccessPaths -contains $vol.Path })
        if ($part.Count -ne 1) { throw "Could not find the partition of the volume labelled $StickLabel." }
        $part = $part[0]
    }
    $disk = Get-Disk -Number $part.DiskNumber
    if ($disk.BusType -ne 'USB' -or $disk.FriendlyName -ne $StickModel) { throw "The volume labelled $StickLabel is not on the $StickModel test stick." }
    if (-not $vol.DriveLetter) {
        # only after the USB + model check: give the stick's partition a drive letter (Windows keeps it until unplugged)
        Add-PartitionAccessPath -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber -AssignDriveLetter
        $part = Get-Partition -DiskNumber $part.DiskNumber -PartitionNumber $part.PartitionNumber
        if (-not $part.DriveLetter) { throw "Could not give the $StickLabel partition a drive letter." }
        Write-Host ("Gave the stick's {0} partition the drive letter {1}:" -f $StickLabel, $part.DriveLetter)
    }
    $letter = [string]$part.DriveLetter
    $dirty = (& fsutil.exe dirty query "${letter}:" 2>&1 | Out-String)
    if ($dirty -notmatch 'NOT Dirty') { throw "${letter}: is marked dirty; repair it first (chkdsk ${letter}: /f)." }
    return [pscustomobject]@{ Letter = $letter; Root = "${letter}:\"; Disk = $disk.Number }
}

function Get-FirmwareEntries {
    # the blocks of 'bcdedit /enum firmware' as objects: Id, Description
    # bcdedit ends this list with an error when an entry points at a partition that no longer exists (a new image changes the
    # partition's id), after it has printed the entries; the text counts then, but only when our own entry is in it
    $ErrorActionPreference = 'Continue'
    $text = (& bcdedit.exe /enum firmware 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0 -and -not $text.Contains($EntryName)) { throw "bcdedit /enum firmware failed: $($text.Trim())" }
    $entries = @()
    foreach ($block in ($text -split "(?:\r?\n){2,}")) {
        $id = $null
        $desc = $null
        foreach ($line in ($block -split "\r?\n")) {
            if ($line -match '^identifier\s+(\{.+\})\s*$') { $id = $Matches[1] }
            if ($line -match '^description\s+(.+?)\s*$') { $desc = $Matches[1] }
        }
        if ($id) { $entries += [pscustomobject]@{ Id = $id; Description = $desc } }
    }
    return $entries
}

function Get-DisplayOrder {
    # the ids of the firmware's normal boot order. bcdedit prints the first id on the 'displayorder' line and
    # every further id on its own indented line below it, so all those lines are read, not only the first one.
    param([string]$Text = (Invoke-Bcdedit @('/enum', '{fwbootmgr}')))
    $ids = @()
    $inside = $false
    foreach ($line in ($Text -split "\r?\n")) {
        if ($line -match '^displayorder\s+(\{[^}]+\})\s*$') { $ids += $Matches[1]; $inside = $true; continue }
        if ($inside -and $line -match '^\s+(\{[^}]+\})\s*$') { $ids += $Matches[1]; continue }
        $inside = $false
    }
    return , $ids
}

function Get-OurEntry {
    $mine = @(Get-FirmwareEntries | Where-Object { $_.Description -eq $EntryName })
    if ($mine.Count -gt 1) { throw "More than one firmware entry is named '$EntryName'; remove the extra ones by hand." }
    if ($mine.Count -eq 1) { return $mine[0] }
    return $null
}

function Test-EntryTarget {
    # does the text of 'bcdedit /enum <our id>' point at the stick's boot partition?
    param([string]$Text, [string]$Letter)
    return $Text -match ('(?m)^device\s+partition=' + [regex]::Escape($Letter) + ':\s*$')
}

function Repair-EntryTarget {
    # writing a new image gives the partition a new id; our entry then points at nothing ('device unknown') and cannot be started
    param($Stick, $FwEntry)
    if (Test-EntryTarget (Invoke-Bcdedit @('/enum', $FwEntry.Id)) $Stick.Letter) { return }
    Invoke-Bcdedit @('/set', $FwEntry.Id, 'device', ("partition={0}:" -f $Stick.Letter)) | Out-Null
    if (-not (Test-EntryTarget (Invoke-Bcdedit @('/enum', $FwEntry.Id)) $Stick.Letter)) { throw "The firmware entry $($FwEntry.Id) does not point at $($Stick.Letter): and could not be repaired." }
    Write-Output "Pointed the firmware entry $($FwEntry.Id) at the stick's current boot partition again ($($Stick.Letter):)."
}

function Read-GrubEnv {
    param([string]$Path)
    $vars = [ordered]@{}
    if (-not (Test-Path -LiteralPath $Path)) { return $vars }
    $bytes = [IO.File]::ReadAllBytes($Path)
    if ($bytes.Length -ne $GrubEnvSize) { return $vars }
    $text = [Text.Encoding]::ASCII.GetString($bytes)
    if (-not $text.StartsWith($GrubEnvHeader)) { return $vars }
    foreach ($line in $text.Substring($GrubEnvHeader.Length).Split("`n")) {
        $i = $line.IndexOf('=')
        if ($i -gt 0 -and -not $line.StartsWith('#')) { $vars[$line.Substring(0, $i)] = $line.Substring($i + 1) }
    }
    return $vars
}

function Write-GrubEnv {
    param([string]$Path, $Vars)
    $body = ''
    foreach ($key in $Vars.Keys) { $body += ("{0}={1}`n" -f $key, $Vars[$key]) }
    $block = $GrubEnvHeader + $body
    if ($block.Length -gt $GrubEnvSize) { throw 'grubenv variables do not fit one block' }
    $block = $block + ('#' * ($GrubEnvSize - $block.Length))
    [IO.File]::WriteAllBytes($Path, [Text.Encoding]::ASCII.GetBytes($block))
}

function Clear-NextEntry {
    param($Stick)
    $path = Join-Path $Stick.Root 'boot\grub\grubenv'
    if (-not (Test-Path -LiteralPath $path)) { return }
    $vars = Read-GrubEnv $path
    if ($vars.Contains('next_entry') -or $vars.Contains('fz_return')) {
        $vars.Remove('next_entry')
        $vars.Remove('fz_return')
        Write-GrubEnv $path $vars
        Write-Output "Cleared the stick's one-shot menu setting."
    }
}

function Test-MenuEntryId {
    param($Stick, [string]$Id)
    $cfg = Join-Path $Stick.Root 'boot\grub\grub.cfg'
    return ((Get-Content -LiteralPath $cfg -Raw) -match ('--id {0} ' -f [regex]::Escape($Id)))
}

function Get-SelftestTarget {
    # the self-test menu id that Run should select, or $null when an older menu has no self-test entry
    param($Stick)
    if ($PreviousKernel) {
        if (-not (Test-MenuEntryId $Stick $PrevSelftestId)) { throw "The stick's menu has no previous-kernel self-test (--id $PrevSelftestId)." }
        return $PrevSelftestId
    }
    if ($NewKernel) {
        if (Test-MenuEntryId $Stick $OldNextSelftestId) { return $OldNextSelftestId }
        if (Test-MenuEntryId $Stick $SelftestId) { return $SelftestId }
        throw "The stick's menu has no self-test entry (--id $SelftestId)."
    }
    if (Test-MenuEntryId $Stick $SelftestId) { return $SelftestId }
    return $null
}

function Set-NextEntry {
    # -Return marks an unattended start: FroodzOS then always comes back to Windows (fz-return)
    param($Stick, [string]$EntryId, [switch]$Return)
    $path = Join-Path $Stick.Root 'boot\grub\grubenv'
    $vars = Read-GrubEnv $path
    $vars['next_entry'] = $EntryId
    if ($Return) { $vars['fz_return'] = '1' } else { $vars.Remove('fz_return') }
    Write-GrubEnv $path $vars
    Write-Output ("Set the stick's one-shot menu entry to {0} (the first boot after the one-time start)." -f $EntryId)
}

function Resolve-MenuEntry {
    # -Entry is either the menu order counted from 0 or an id (--id <value>); returns the title the menu shows
    param($Stick, [string]$Entry)
    $cfg = Join-Path $Stick.Root 'boot\grub\grub.cfg'
    $menu = @(Get-Content -LiteralPath $cfg | Where-Object { $_ -match '^menuentry ' })
    if ($menu.Count -eq 0) { throw "The stick's menu has no entries." }
    if ($Entry -match '^\d+$') {
        $index = [int]$Entry
        if ($index -ge $menu.Count) { throw ("Menu entry {0} does not exist: the stick's menu has entries 0..{1}." -f $Entry, ($menu.Count - 1)) }
        $line = $menu[$index]
    } else {
        $pattern = '--id\s+' + [regex]::Escape($Entry) + '(\s|$)'
        $found = @($menu | Where-Object { $_ -match $pattern })
        if ($found.Count -eq 0) { throw ("Menu entry id '{0}' is not in the stick's menu (entries 0..{1})." -f $Entry, ($menu.Count - 1)) }
        $line = $found[0]
    }
    if ($line -match "^menuentry\s+'([^']*)'") { return $Matches[1] }
    return 'untitled entry'
}

function Set-OneTimeStart {
    # the firmware's one-time start (BootNext): used up at the next start, the normal boot order is never touched
    param($Entry, $Stick)
    try {
        Invoke-Bcdedit @('/set', '{fwbootmgr}', 'bootsequence', $Entry.Id) | Out-Null
    } catch {
        # bcdedit can report an error and still leave the one-time start set: take everything back
        $why = $_.Exception.Message
        Undo-Arm $Stick
        throw "Not restarting, everything was taken back: $why"
    }
}

function Invoke-Restart {
    # the same optional, cancellable restart for Run and Start
    if ($Restart) {
        # /g is the same restart, after which Windows signs the last user in by itself and leaves the screen locked
        $how = if ($SignIn) { '/g' } else { '/r' }
        & shutdown.exe $how /t $Delay /c "FroodzOS stick test starts in $Delay s. Cancel with: shutdown /a" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Windows refused the restart (shutdown $how, exit $LASTEXITCODE). The one-time start is still set; withdraw it with: Cancel" }
        Write-Output "Restarting in $Delay s. Cancel with:  shutdown /a   (then: fz-stick-test.ps1 Cancel)"
    } else {
        Write-Output 'Restart when you are ready (nothing happens until then). To withdraw: Cancel.'
    }
}

function Assert-StickReady {
    param($Stick)
    $cfg = Join-Path $Stick.Root 'boot\grub\grub.cfg'
    $text = Get-Content -LiteralPath $cfg -Raw
    if ($text -notmatch '--id fz_windows') { throw "The stick's menu has no Windows entry (needs the r51 or newer test build)." }
    if ($text -notmatch 'fz_test_autorun=1') { throw "The stick's test entries do not start the automatic test (needs the r51 or newer test build)." }
}

function Test-Marker {
    # exact, as the boot reads it: a carriage return at the end would already make the boot ignore the file
    param([string]$Root)
    $path = Join-Path $Root $MarkerName
    return ((Test-Path -LiteralPath $path) -and [IO.File]::ReadAllText($path).TrimEnd([char]10) -ceq $MarkerText)
}

function Repair-Marker {
    # without this file the stick stays read-only after the boot and keeps no logs (c6, 2026-12-26: the test did not start)
    param([string]$Root)
    if (Test-Marker $Root) { return }
    [IO.File]::WriteAllText((Join-Path $Root $MarkerName), "$MarkerText`n", (New-Object Text.UTF8Encoding($false)))
    Write-Output "Put the log marker file back on the stick ($MarkerName)."
}

function Test-OnBattery {
    # true only when Windows says the charger is not connected
    $state = @(Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus -ErrorAction SilentlyContinue)
    return ($state.Count -gt 0 -and @($state | Where-Object { $_.PowerOnline }).Count -eq 0)
}

function Get-RunProblems {
    # everything the requested parts need, checked before anything is armed; one line per problem, none = complete
    param([string]$Root, [long]$FreeBytes, [bool]$NeedLoad, [bool]$NeedWindowsTests, [bool]$NeedAndroid, [bool]$OnBattery)
    if ($FreeBytes -lt $MinFreeBytes) { "less than $($MinFreeBytes / 1MB) MB free on the stick's boot partition" }
    if ($NeedLoad -and $OnBattery) { 'the charger is not connected (the load part needs it)' }
    if ($NeedWindowsTests) {
        foreach ($name in $WindowsTestFiles) {
            if (-not (Test-Path -LiteralPath (Join-Path $Root "FroodzOS-addons\windows-tests\$name"))) { "missing FroodzOS-addons\windows-tests\$name" }
        }
    }
    if ($NeedAndroid) {
        $dir = Join-Path $Root 'FroodzOS-addons\android-apks'
        $list = Join-Path $dir 'apps.tsv'
        if (-not (Test-Path -LiteralPath $list)) { 'missing FroodzOS-addons\android-apks\apps.tsv'; return }
        $rows = @(Get-Content -LiteralPath $list | Where-Object { $_.Trim() -and -not $_.StartsWith('#') })
        if ($rows.Count -eq 0) { 'FroodzOS-addons\android-apks\apps.tsv lists no app' }
        foreach ($row in $rows) {
            $f = $row.Split("`t")
            if ($f.Count -lt 3) { "unreadable line in apps.tsv: $row"; continue }
            $apk = Join-Path $dir $f[1].Trim()
            if (-not (Test-Path -LiteralPath $apk)) { "missing FroodzOS-addons\android-apks\$($f[1].Trim())"; continue }
            if ((Get-FileHash -LiteralPath $apk -Algorithm SHA256).Hash -ne $f[2].Trim()) { "damaged file FroodzOS-addons\android-apks\$($f[1].Trim())" }
        }
    }
}

function Get-ArmedProblems {
    # reads back what Run has just written; one line per problem, none = armed
    param([string]$Root, [string]$Json, [string]$NextEntry, [string]$EntryId, [string]$FirmwareText)
    if (-not (Test-Marker $Root)) { "the marker file $MarkerName is not on the stick" }
    $request = Join-Path $Root 'FroodzOS-autorun\request.json'
    if (-not (Test-Path -LiteralPath $request) -or [IO.File]::ReadAllText($request) -cne $Json) { 'the request on the stick is not the one just written' }
    if ($NextEntry) {
        $vars = Read-GrubEnv (Join-Path $Root 'boot\grub\grubenv')
        if ($vars['next_entry'] -cne $NextEntry) { "the stick's one-shot menu entry is not $NextEntry" }
    }
    if ($FirmwareText -notmatch ('(?m)^bootsequence\s+' + [regex]::Escape($EntryId) + '\s*$')) { 'the one-time start is not set in the firmware' }
}

function Undo-Arm {
    param($Stick)
    try { Invoke-Bcdedit @('/deletevalue', '{fwbootmgr}', 'bootsequence') | Out-Null } catch { Write-Verbose 'no one-shot start was set' }
    $req = Join-Path $Stick.Root 'FroodzOS-autorun\request.json'
    if (Test-Path -LiteralPath $req) { Remove-Item -LiteralPath $req }
    Clear-NextEntry $Stick
}

function Show-Status {
    param($Stick, $Entry)
    Write-Output ("Stick:           {0}: (disk {1}, {2}, not dirty)" -f $Stick.Letter, $Stick.Disk, $StickModel)
    Write-Output ("Firmware entry:  {0}" -f $(if ($Entry) { $Entry.Id + '  ' + $Entry.Description } else { 'none (run: Setup -Yes)' }))
    $fw = Invoke-Bcdedit @('/enum', '{fwbootmgr}')
    Write-Output ("Firmware boot:   displayorder {0}" -f ((Get-DisplayOrder $fw) -join ' '))
    $order = $fw -split "\r?\n" | Where-Object { $_ -match '^bootsequence\s' }
    foreach ($line in $order) { Write-Output ("Firmware boot:   {0}" -f ($line -replace '\s+', ' ')) }
    $req = Join-Path $Stick.Root 'FroodzOS-autorun\request.json'
    Write-Output ("Request on stick: {0}" -f $(if (Test-Path -LiteralPath $req) { (Get-Content -LiteralPath $req -Raw).Trim() -replace '\s+', ' ' } else { 'none' }))
    $grubenv = Read-GrubEnv (Join-Path $Stick.Root 'boot\grub\grubenv')
    Write-Output ("Stick next_entry: {0}" -f $(if ($grubenv.Contains('next_entry') -and $grubenv['next_entry']) { $grubenv['next_entry'] } else { 'none' }))
    $cfg = Join-Path $Stick.Root 'boot\grub\grub.cfg'
    $menu = Get-Content -LiteralPath $cfg -Raw
    Write-Output ("Stick menu has the Windows entry: {0}; automatic test flag on the test entries: {1}; self-test entry: {2}" -f ($menu -match '--id fz_windows'), ($menu -match 'fz_test_autorun=1'), ($menu -match '--id fz_selftest'))
}

function Invoke-Setup {
    param($Stick)
    $existing = Get-OurEntry
    if ($existing) { Write-Output 'The firmware entry already exists.'; Repair-EntryTarget $Stick $existing; return }
    $before = Get-DisplayOrder
    $copied = Invoke-Bcdedit @('/copy', '{bootmgr}', '/d', $EntryName)
    if ($copied -notmatch '(\{[0-9a-fA-F-]{36}\})') { throw "Could not read the new entry's id from: $copied" }
    $id = $Matches[1]
    try {
        Invoke-Bcdedit @('/set', $id, 'device', ("partition={0}:" -f $Stick.Letter)) | Out-Null
        Invoke-Bcdedit @('/set', $id, 'path', $EntryPath) | Out-Null
        # the new entry must never become part of the normal boot order
        # (bcdedit /copy can put it there; it may be on any line of the multi-line displayorder)
        if ((Get-DisplayOrder) -contains $id) { Invoke-Bcdedit @('/set', '{fwbootmgr}', 'displayorder', $id, '/remove') | Out-Null }
        if ((Get-DisplayOrder) -contains $id) { throw "The new entry $id is still in the normal boot order." }
    } catch {
        # never leave a half-made entry behind: it would look like a good one next time
        $why = $_.Exception.Message
        try { Invoke-Bcdedit @('/delete', $id) | Out-Null } catch { $why += "  (and the new entry $id could not be removed again: remove it with  bcdedit /delete $id )" }
        throw "Setup failed, the new entry was rolled back: $why"
    }
    Write-Output "Created firmware entry $id ('$EntryName') -> ${EntryPath} on $($Stick.Letter):"
    $detail = ((Invoke-Bcdedit @('/enum', $id)) -split "\r?\n" | Where-Object { $_ -match '^(device|path|description)\s' }) -replace '\s+', ' '
    foreach ($line in $detail) { Write-Output ("  {0}" -f $line) }
    Write-Output ("Boot order before: {0}" -f ($before -join ' '))
    Write-Output ("Boot order after:  {0}" -f ((Get-DisplayOrder) -join ' '))
}

function Assert-RunComplete {
    param($Stick)
    $free = (Get-Volume -DriveLetter $Stick.Letter).SizeRemaining
    $problems = @(Get-RunProblems $Stick.Root $free ([bool]($Load -or $Gate05)) ([bool]$Gate05) ([bool]$Android) (Test-OnBattery))
    if ($problems.Count) { throw ("The stick is not ready, nothing was armed: " + ($problems -join '; ')) }
}

function Assert-UpdateCycleStick {
    # the update cycle needs the two-slot image and both update folders on the same stick disk
    param($Stick)
    $parts = @(Get-Partition -DiskNumber $Stick.Disk)
    $vols = @(Get-Volume)
    $onDisk = @($vols | Where-Object { $vol = $_; @($parts | Where-Object { $_.AccessPaths -contains $vol.Path }).Count -gt 0 })
    $labels = @($onDisk | ForEach-Object { $_.FileSystemLabel })
    if ($labels -notcontains 'FROODZ_B') { throw "The stick's disk has no partition labelled FROODZ_B; -UpdateCycle needs the two-slot image." }
    if ($labels -notcontains 'FZ_UPDATES') { throw "The stick's disk has no partition labelled FZ_UPDATES; -UpdateCycle needs the updates partition." }
    $updates = @($onDisk | Where-Object { $_.FileSystemLabel -eq 'FZ_UPDATES' })[0]
    if ($updates.DriveLetter) {
        $root = "$($updates.DriveLetter):\"
        foreach ($name in @('update-1', 'update-2')) {
            foreach ($file in @('manifest.json', 'manifest.sig')) {
                if (-not (Test-Path -LiteralPath (Join-Path $root "$name\$file"))) {
                    throw "FZ_UPDATES\$name\$file is missing; -UpdateCycle needs both update folders with manifest.json and manifest.sig."
                }
            }
        }
    }
}

function Invoke-Run {
    param($Stick)
    Assert-StickReady $Stick
    if ($Recovery -and -not ((Get-Content -LiteralPath (Join-Path $Stick.Root 'boot\grub\grub.cfg') -Raw) -match '--id fz_recovery')) {
        throw "The stick's menu has no recovery entry (--id fz_recovery); -Recovery needs a build with the opt-in B3 leg."
    }
    $loadRequested = [bool]($Load -or $Gate05)
    Assert-RunComplete $Stick
    if ($UpdateCycle) { Assert-UpdateCycleStick $Stick }
    $entry = Get-OurEntry
    if (-not $entry) { throw 'No firmware entry yet: run  Setup -Yes  first (or OneShot -Yes).' }
    $target = Get-SelftestTarget $Stick
    Repair-EntryTarget $Stick $entry
    Repair-Marker $Stick.Root
    if ($target) {
        Set-NextEntry $Stick $target -Return
    } else {
        Clear-NextEntry $Stick
    }
    $dir = Join-Path $Stick.Root 'FroodzOS-autorun'
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $epoch = [int64][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $request = [ordered]@{ version = 1; id = $stamp; created_epoch = $epoch; load = $loadRequested; recovery = [bool]$Recovery; minutes = $Gate05Minutes; then = $Then; rearm = (-not $NoRearm) }
    if ($Gate05) { $request['gate05'] = $true }
    if ($FanCompare) { $request['fan_compare'] = $true }
    if ($Android) { $request['android'] = $true }
    if ($UpdateCycle) { $request['update_cycle'] = $true }
    if ($ProveWatchdog) { $request['watchdog_proof'] = $true }
    if ($Extra) {
        if (@($Extra | Select-Object -Unique).Count -ne @($Extra).Count) { throw 'Refusing: -Extra repeats a test id.' }
        $request['extra'] = @($Extra)
    }
    $json = ($request | ConvertTo-Json -Compress)
    [IO.File]::WriteAllText((Join-Path $dir 'request.json'), $json, (New-Object Text.UTF8Encoding($false)))
    $last = Join-Path $dir 'last-result.txt'
    if (Test-Path -LiteralPath $last) { Remove-Item -LiteralPath $last }     # the stick writes a new one when it starts
    foreach ($name in @('return-guard.txt') + $(if ($ProveWatchdog) { @('watchdog-proof.txt') })) {
        $old = Join-Path $dir $name
        if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old }
    }
    Write-VolumeCache -DriveLetter $Stick.Letter -ErrorAction SilentlyContinue
    Set-OneTimeStart $entry $Stick
    $bad = @(Get-ArmedProblems $Stick.Root $json $(if ($target) { $target }) $entry.Id (Invoke-Bcdedit @('/enum', '{fwbootmgr}')))
    if ($bad.Count) {
        Undo-Arm $Stick
        throw ("Not restarting, everything was taken back: " + ($bad -join '; '))
    }
    Write-Output 'Checked: the marker, the request, the menu setting and the one-time start are all in place.'
    Write-Output "Request $stamp written to the stick: $json"
    Write-Output "The firmware will start the stick ONCE on the next restart ($($entry.Id))."
    if ($loadRequested) { Write-Output 'The load part needs you at the laptop with the charger plugged in.' }
    if ($Gate05) { Write-Output "The 0.5 load gate (fz-05-load) is included: $Gate05Minutes min on the text console, abort 95 C, charger required; the desktop is closed for it." }
    if ($FanCompare) { Write-Output "The fan comparison under load is included: firmware and fz-fan-helper phases of $Gate05Minutes min each, with cool-down between." }
    if ($Android) { Write-Output 'The Android app check is included: boot 1 installs and launches the APKs in FroodzOS-addons\android-apks, boot 2 re-checks them after the restart; nothing is downloaded or initialised (a missing image or APK folder records SKIP and INCOMPLETE).' }
    if ($Recovery) { Write-Output 'The recovery check (B3) is included: the stick restarts into its text-console recovery entry once, runs the check by itself, then ends as asked.' }
    if ($UpdateCycle) { Write-Output 'The signed update cycle is included: fz-update-cycle runs two updates and one undo, each with a restart, then ends as asked.' }
    Invoke-Restart
}

if (-not (Test-Admin)) { throw 'Run this from an elevated PowerShell (Run as administrator): it uses bcdedit.' }

switch ($Action) {
    'Status' {
        $stick = Get-TestStick
        Show-Status $stick (Get-OurEntry)
    }
    'Setup' {
        if (-not $Yes) { throw "Refusing: Setup creates one firmware boot entry ('$EntryName'). Pass -Yes." }
        Invoke-Setup (Get-TestStick)
    }
    'Run' {
        if (-not $Yes) { throw 'Refusing: Run arms a one-shot start of the stick on the next restart. Pass -Yes.' }
        Invoke-Run (Get-TestStick)
    }
    'OneShot' {
        # One-Shot BootNext: everything in one go. The checks come first, so nothing is created for a stick that is not ready.
        if (-not $Yes) { throw "Refusing: OneShot may create the firmware entry '$EntryName' and arms a one-shot start of the stick. Pass -Yes." }
        $stick = Get-TestStick
        Assert-StickReady $stick
        Assert-RunComplete $stick
        if ($UpdateCycle) { Assert-UpdateCycleStick $stick }
        Invoke-Setup $stick
        Invoke-Run $stick
    }
    'Start' {
        if (-not $Yes) { throw 'Refusing: Start arms a one-shot start of the stick on the next restart. Pass -Yes.' }
        if (-not $Entry) { throw 'Refusing: Start needs -Entry (a menu number counted from 0, or an id such as fz_windows).' }
        $stick = Get-TestStick
        Assert-StickReady $stick
        $request = Join-Path $stick.Root 'FroodzOS-autorun\request.json'
        if (Test-Path -LiteralPath $request) { throw 'A test request is waiting on the stick; run Cancel first.' }
        $menuEntry = [string]$Entry
        $title = Resolve-MenuEntry $stick $menuEntry
        # not $entry: PowerShell names ignore case, so that would overwrite the -Entry parameter
        $fwEntry = Get-OurEntry
        if (-not $fwEntry) { throw 'No firmware entry yet: run  Setup -Yes  first (or OneShot -Yes).' }
        Repair-EntryTarget $stick $fwEntry
        Set-NextEntry $stick $menuEntry
        Set-OneTimeStart $fwEntry $stick
        Write-Output ("The firmware will start the stick ONCE on the next restart ({0}) and open menu entry '{1}' ({2})." -f $fwEntry.Id, $title, $menuEntry)
        Write-Output 'No request is written, so the automatic test cannot start. To withdraw:  fz-stick-test.ps1 Cancel'
        Invoke-Restart
    }
    'Cancel' {
        if ((Invoke-Quiet { shutdown.exe /a }) -eq 0) { Write-Output 'Stopped the pending restart.' }
        if ((Invoke-Quiet { bcdedit.exe /deletevalue '{fwbootmgr}' bootsequence }) -eq 0) { Write-Output 'Removed the one-shot start from the firmware.' } else { Write-Output 'No one-shot start was set.' }
        $stick = $null
        try { $stick = Get-TestStick } catch { Write-Output "Stick not checked: $($_.Exception.Message)" }
        if ($stick) {
            $req = Join-Path $stick.Root 'FroodzOS-autorun\request.json'
            if (Test-Path -LiteralPath $req) { Remove-Item -LiteralPath $req; Write-Output 'Removed the request from the stick.' }
            $leg = Join-Path $stick.Root 'FroodzOS-autorun\recovery.json'
            if (Test-Path -LiteralPath $leg) { Remove-Item -LiteralPath $leg; Write-Output 'Removed the pending recovery check from the stick.' }
            Clear-NextEntry $stick
        }
    }
    'Report' {
        $stick = Get-TestStick
        $last = Join-Path $stick.Root 'FroodzOS-autorun\last-result.txt'
        if (Test-Path -LiteralPath $last) { Write-Output ("Automatic start: {0}" -f (Get-Content -LiteralPath $last -Raw).Trim()) }
        elseif (Test-Path -LiteralPath (Join-Path $stick.Root 'FroodzOS-autorun\request.json')) {
            Write-Output 'Automatic start: the request is still waiting on the stick, so the test has not started.'
        }
        $guard = Join-Path $stick.Root 'FroodzOS-autorun\return-guard.txt'
        if (Test-Path -LiteralPath $guard) { Write-Output ("Return guard: {0}" -f (Get-Content -LiteralPath $guard -Raw).Trim()) }
        $proof = Join-Path $stick.Root 'FroodzOS-autorun\watchdog-proof.txt'
        if (Test-Path -LiteralPath $proof) {
            $line = @(Get-Content -LiteralPath $proof | Where-Object { $_.Trim() })[-1]
            $verdict = if ($line -match ': ARMED:') { 'PASS: the hardware watchdog restarted the laptop' }
                       elseif ($line -match ': SURVIVED:') { 'FAIL: the hardware watchdog did not restart the laptop' }
                       else { 'NOT RUN' }
            Write-Output ("Watchdog check: {0}  ({1})" -f $verdict, $line)
        }
        $logs = Join-Path $stick.Root 'Logs'
        $latest = Get-ChildItem -LiteralPath $logs -Recurse -Filter 'fz-04-all-*.txt' -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
        if (-not $latest) { Write-Output 'No fz-04-all summary on the stick yet.'; break }
        Write-Output ("Latest summary: {0}  ({1} UTC file time)" -f $latest.FullName, $latest.LastWriteTimeUtc.ToString('s'))
        Get-Content -LiteralPath $latest.FullName
        $done = Get-ChildItem -LiteralPath (Join-Path $stick.Root 'FroodzOS-autorun\done') -Filter '*.json' -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
        if ($done) { Write-Output ("Last request handled: {0}" -f (Get-Content -LiteralPath $done.FullName -Raw).Trim()) }
    }
    'Remove' {
        # not $entry: PowerShell names ignore case, and -Entry is a [string] parameter (an object assigned to it loses its Id)
        if (-not $Yes) { throw "Refusing: Remove deletes the firmware entry '$EntryName'. Pass -Yes." }
        $fwEntry = Get-OurEntry
        if (-not $fwEntry) { Write-Output 'No such firmware entry; nothing to remove.'; break }
        try { Invoke-Bcdedit @('/deletevalue', '{fwbootmgr}', 'bootsequence') | Out-Null } catch { Write-Verbose 'no one-shot start was set' }
        Invoke-Bcdedit @('/delete', $fwEntry.Id) | Out-Null
        Write-Output "Removed firmware entry $($fwEntry.Id) ('$EntryName')."
    }
}
