param([ValidateSet('install','update','rollback','recover')][string]$Mode='install', [switch]$LibraryOnly)
$ErrorActionPreference='Stop'
$Identity='TECTRA_RoofStudio.extension'
$Product='tectra-roof-studio'
$Package=Split-Path -Parent $PSScriptRoot
$Source=Join-Path $Package $Identity
function Assert-PlainPath([string]$Path) {
    $p=[IO.Path]::GetFullPath($Path)
    if ($p -match '^\\\\') {throw 'Network roots are not supported for atomic deployment.'}
    # Check every ancestor, root first, without repeated PowerShell provider
    # resolution. A missing path is allowed; access or other IO errors fail closed.
    $ancestors=New-Object 'System.Collections.Generic.List[string]'
    while ($p) {
        $ancestors.Add($p)
        $parent=[IO.Path]::GetDirectoryName($p)
        if (!$parent -or $parent -eq $p) {break}; $p=$parent
    }
    for ($i=$ancestors.Count-1; $i -ge 0; $i--) {
        $p=$ancestors[$i]
        try {$attributes=[IO.File]::GetAttributes($p)} catch {
            $cause=$_.Exception.GetBaseException()
            if ($cause -is [IO.FileNotFoundException] -or $cause -is [IO.DirectoryNotFoundException]) {continue}
            throw
        }
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) {throw "Reparse point refused: $p"}
    }
}
# Shared, Windows PowerShell 5.1-compatible atomic write. Retain the previous
# valid file under a unique sibling name; no delete-before-replace fallback.
function Write-AtomicText([string]$Path,[string]$Text,[switch]$Compact) {
    if ([string]::IsNullOrWhiteSpace($Path) -or ![IO.Path]::IsPathRooted($Path) -or ($env:OS -eq 'Windows_NT' -and $Path -notmatch '^[A-Za-z]:[\\/]')) {throw 'Absolute file path required'}
    $Path=[IO.Path]::GetFullPath($Path); Assert-PlainPath $Path
    $parent=[IO.Path]::GetDirectoryName($Path)
    if (!$parent -or !(Test-Path -LiteralPath $parent -PathType Container)) {throw 'Report parent directory unavailable'}
    if ((Test-Path -LiteralPath $Path) -and !(Test-Path -LiteralPath $Path -PathType Leaf)) {throw 'Report destination is not a file'}
    $nonce=[Guid]::NewGuid().ToString('N'); $tmp=$Path+'.'+$nonce+'.tmp'; $previous=$Path+'.previous-'+$nonce
    Assert-PlainPath $tmp; Assert-PlainPath $previous
    if ((Test-Path -LiteralPath $tmp) -or (Test-Path -LiteralPath $previous)) {throw 'Atomic sibling path already exists'}
    $bytes=[System.Text.UTF8Encoding]::new($false).GetBytes($Text)
    $stream=$null; $created=$false
    try {
        $stream=[IO.File]::Open($tmp,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None); $created=$true
        $stream.Write($bytes,0,$bytes.Length); $stream.Flush($true); $stream.Dispose(); $stream=$null
        Assert-PlainPath $Path; Assert-PlainPath $tmp; Assert-PlainPath $previous
        if (Test-Path -LiteralPath $Path) {[IO.File]::Replace($tmp,$Path,$previous)} else {[IO.File]::Move($tmp,$Path)}
        # Only production report stages opt in, after the prior operation is archived.
        # Delete only the unique backup created by this invocation, and only after
        # reading back the exact new text. Journal and generic writer retain backups.
        if ($Compact) {
            Assert-PlainPath $Path
            if ([IO.File]::ReadAllText($Path) -cne $Text) {throw 'Atomic report readback failed'}
            if (Test-Path -LiteralPath $previous -PathType Leaf) {
                try {Assert-PlainPath $previous; [IO.File]::Delete($previous)} catch {Write-Warning 'Report stage backup retained for safety'}
            }
        }
    } finally {
        if ($stream) {$stream.Dispose()}
        # On failure the prior destination/backup is never deleted. Preserve an
        # interrupted process's orphan temp; only this invocation's temp is cleaned.
        if ($created) {try {Assert-PlainPath $tmp; if (Test-Path -LiteralPath $tmp -PathType Leaf) {[IO.File]::Delete($tmp)}} catch {Write-Warning 'Atomic temporary evidence retained'}}
    }
}
# Safe failure messages are allowlisted categories, not arbitrary local paths.
function Get-FailureDetail($Record) {
    $inv=$Record.InvocationInfo; $ex=$Record.Exception; $type=$ex.GetType().FullName
    $inner=$ex.InnerException; $innerType=''; if ($inner) {$innerType=$inner.GetType().FullName}
    $msg=[string]$ex.Message
    $reason='Operation failed; raw message withheld from exported evidence.'; $errorId='INSTALL_UNKNOWN'
    $safeMessages=@{
        'Expected tree identity invalid'='TREE_IDENTITY_INVALID'
        'Verified tree identity changed'='TREE_IDENTITY_CHANGED'
        'Recovery move identity changed'='RECOVERY_MOVE_IDENTITY_CHANGED'
        'Backup destination occupied unexpectedly'='BACKUP_DESTINATION_OCCUPIED'
        'Unresolved TECTRA model operation; independent recovery review required'='MODEL_OPERATION_UNRESOLVED'
        'Invalid userextensions value'='CONFIG_ROOT_VALUE'
        'Malformed userextensions JSON'='CONFIG_JSON_MALFORMED'
        'Unsupported userextensions format'='CONFIG_ROOT_FORMAT'
        'Ambiguous userextensions configuration'='CONFIG_DUPLICATE_KEY'
        'Ambiguous core configuration section'='CONFIG_DUPLICATE_SECTION'
        'Invalid configuration section'='CONFIG_SECTION'
        'Invalid configuration file'='CONFIG_FILE'
        'Atomic report readback failed'='REPORT_READBACK'
        'No explicit custom root setting in config'='CONFIG_ROOT_MISSING'
        'No available configured extension roots'='CONFIG_ROOT_UNAVAILABLE'
        'Configured roots not confirmed'='CONFIG_NOT_CONFIRMED'
        'Relative registered root refused'='CONFIG_RELATIVE_ROOT'
        'Invalid registered extension root'='CONFIG_INVALID_ROOT'
        'Drive root refused'='CONFIG_DRIVE_ROOT'
        'Extension or deployment subdirectory refused as root'='CONFIG_NESTED_ROOT'
        'Mandatory installer fixture failed or was skipped'='FIXTURE_FAILED'
        'Mandatory installer fixtures did not complete'='FIXTURE_INCOMPLETE'
        'Missing or invalid fixture result'='FIXTURE_RESULT_MISSING'
        'Fixture evidence is stale or invalid'='FIXTURE_STALE'
        'Child process execution or exit verification failed'='CHILD_PROCESS_FAILED'
        'Unexpected or duplicate fixture result'='FIXTURE_DUPLICATE'
        'Mandatory full workflow safety probe failed or incomplete'='WORKFLOW_FAILED'
        'Full workflow probe evidence missing'='WORKFLOW_RESULT_MISSING'
        'Destination discovery fixture failure'='DISCOVERY_TEST_FAILED'
        'Prior compatibility report exceeds safe archive limit'='REPORT_ARCHIVE_LIMIT'
        'Prior evidence archive verification failed'='REPORT_ARCHIVE_INTEGRITY'
        'Evidence archive requires TECTRA RoofStudio report directory'='REPORT_ARCHIVE_PATH'
        'Empty array lost default root'='CONFIG_EMPTY_TEST'
        'JSON array lost element or order'='CONFIG_ARRAY_TEST'
        'Duplicate roots not normalized'='CONFIG_DUPLICATE_TEST'
        'Escaped Windows paths decoded incorrectly'='CONFIG_ESCAPE_TEST'
        'Fallback lost custom root'='CONFIG_FALLBACK_TEST'
        'Actionable config failure not retained'='CONFIG_DIAGNOSTIC_TEST'
        'Private exception leaked'='CONFIG_PRIVACY_TEST'
        'Full isolated workflow returned failure'='WORKFLOW_DEPLOY_FAILED'
        'Full workflow did not verify installation'='WORKFLOW_NOT_VERIFIED'
        'Repeated preflight evidence incorrect'='WORKFLOW_EVIDENCE_INVALID'
        'Configuration failure reason not retained'='WORKFLOW_DIAGNOSTIC_INVALID'
        'Expected one current failure report'='WORKFLOW_RETENTION_INVALID'
        'Nested workflow diagnostic lost actual failure'='WORKFLOW_NESTED_FAILURE_INVALID'
        'Previous report not preserved'='REPORT_ARCHIVE_TEST'
        'Failure incident not archived'='REPORT_INCIDENT_TEST'
        'Prior failure remains in current report folder'='REPORT_CURRENT_TEST'
        'Redundant stage backups retained'='REPORT_COMPACTION_TEST'
        'Unknown temp file deleted'='REPORT_UNKNOWN_TEMP_TEST'
        'Current operation missing'='REPORT_CURRENT_OPERATION_TEST'
    }
    if ($safeMessages.ContainsKey($msg)) {$reason=$msg; $errorId=$safeMessages[$msg]}
    elseif ($msg -match 'path is not of a legal form|Absolute file path required|parent directory unavailable|not a file') {$reason='Invalid report or deployment path'}
    elseif ($msg -match 'used by another process|sharing violation|locked|Access.*denied|UnauthorizedAccess') {$reason='File locked or access denied'}
    elseif ($msg -match 'checksum|inventory|payload|identity|manifest') {$reason='Payload or identity validation failed'}
    elseif ($msg -match 'fixture|timed out|timeout') {$reason='Mandatory fixture execution or validation failed'}
    elseif ($msg -match 'destination|registered root|discovery|CLI') {$reason='Destination discovery or confirmation failed'}
    elseif ($msg -match 'backup|recovery|journal') {$reason='Deployment recovery requires inspection'}
    $scriptName=''; $function=''; $line=0
    if ($inv) {$scriptName=[IO.Path]::GetFileName([string]$inv.ScriptName); $function=[string]$inv.MyCommand.Name; $line=$inv.ScriptLineNumber}
    if ($scriptName -cnotin @('Deploy.ps1','Preflight.ps1','ProcessRunner.ps1','test_deploy.ps1','test_workflow.ps1','test_process_runner.ps1','test_rc04_c02.ps1')) {$scriptName=''}
    if ($function -notmatch '^[A-Za-z0-9_-]{1,80}$') {$function='script statement'}
    # First stack frame is more useful than MyCommand for method invocation failures.
    if ([string]$Record.ScriptStackTrace -match '^at ([A-Za-z0-9_-]{1,80}),') {$function=$Matches[1]}
    $code=''; if ($inner) {$code=[string]$inner.HResult} else {$code=[string]$ex.HResult}
    if ($errorId -eq 'INSTALL_UNKNOWN' -and $reason -ne 'Operation failed; raw message withheld from exported evidence.') {
        $errorId=switch ($reason) {'Invalid report or deployment path' {'INSTALL_PATH'} 'File locked or access denied' {'INSTALL_ACCESS'} 'Payload or identity validation failed' {'INSTALL_INTEGRITY'} 'Mandatory fixture execution or validation failed' {'INSTALL_FIXTURE'} 'Destination discovery or confirmation failed' {'INSTALL_DISCOVERY'} 'Deployment recovery requires inspection' {'INSTALL_RECOVERY'} default {'INSTALL_UNKNOWN'}}
    }
    return [pscustomobject]@{function=$function;script=$scriptName;line=$line;exception_type=$type;inner_exception_type=$innerType;reason=$reason;error_id=$errorId;error_code=$code}
}
# Independent CREATE-NEW fallback; does not call Write-AtomicText or replace a file.
function Save-FailureFallback([string]$Folder,$Failure) {
    $roots=@(); if ($Folder) {$roots+= $Folder}; $roots+= [IO.Path]::GetTempPath()
    foreach ($dir in $roots) {
        try {
            Assert-PlainPath $dir; if (!(Test-Path -LiteralPath $dir -PathType Container)) {continue}
            $op=[string]$Failure.operation_id; if ($op -notmatch '^[a-f0-9]{32}$') {$op=[Guid]::NewGuid().ToString('N')}
            $path=Join-Path $dir ('TECTRA-install-failure-'+$op+'.json'); Assert-PlainPath $path
            $bytes=[System.Text.UTF8Encoding]::new($false).GetBytes(($Failure | ConvertTo-Json -Depth 10)); if ($bytes.Length -gt 262144) {throw 'Evidence exceeds safe report limit'}
            $stream=[IO.File]::Open($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
            try {$stream.Write($bytes,0,$bytes.Length); $stream.Flush($true)} finally {$stream.Dispose()}
            return $path
        } catch {continue}
    }
    throw 'No writable fallback report directory'
}
# Production history: retain final report from each prior operation, move verified
# TECTRA-owned failure/legacy backups out of the current report directory. Unknown
# files and interrupted invalid JSON are left untouched. No historical deletion.
function Archive-PreviousEvidence([string]$Folder) {
    Assert-PlainPath $Folder
    if ((Split-Path -Leaf $Folder) -ine 'RoofStudio' -or (Split-Path -Leaf (Split-Path -Parent $Folder)) -ine 'TECTRA') {throw 'Evidence archive requires TECTRA RoofStudio report directory'}
    $history=Join-Path $Folder 'evidence-history'; Assert-PlainPath $history
    $files=@(Get-ChildItem -LiteralPath $Folder -File | Where-Object {$_.Name -eq 'compatibility.json' -or $_.Name -match '^compatibility\.json\.previous-[a-f0-9]{32}$|^compatibility\.json\.[a-f0-9]{32}\.tmp$|^TECTRA-install-failure-[a-f0-9]{32}\.json$'})
    foreach ($item in $files) {
        Assert-PlainPath $item.FullName
        if ($item.Length -gt 262144) {if ($item.Name -eq 'compatibility.json') {throw 'Prior compatibility report exceeds safe archive limit'}; continue}
        # Read current bytes before any replacement; a locked current report fails closed.
        try {$raw=[IO.File]::ReadAllText($item.FullName)} catch {if ($item.Name -eq 'compatibility.json') {throw}; continue}
        try {$data=ConvertFrom-Json -InputObject $raw -ErrorAction Stop} catch {$data=$null}
        $op=''; if ($data -and $data.schema -eq 1 -and $data.product -ceq $Product) {
            $op=[string]$data.run_id; if (!$op) {$op=[string]$data.operation_id}
        }
        if ($op -notmatch '^[a-f0-9]{32}$') {
            if ($item.Name -ne 'compatibility.json') {continue}
            # Do not silently overwrite an unrecognized current report; retain exact bytes.
            $op='legacy-'+[Guid]::NewGuid().ToString('N')
        }
        [IO.Directory]::CreateDirectory($history) | Out-Null
        $folderPath=Join-Path $history $op; Assert-PlainPath $folderPath
        [IO.Directory]::CreateDirectory($folderPath) | Out-Null
        $digest=(Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
        $dest=Join-Path $folderPath $item.Name; Assert-PlainPath $dest
        if (Test-Path -LiteralPath $dest) {
            if (!(Test-Path -LiteralPath $dest -PathType Leaf) -or (Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -cne $digest) {
                $dest=Join-Path $folderPath ($item.Name+'.'+[Guid]::NewGuid().ToString('N')); Assert-PlainPath $dest
            }
        }
        if (!(Test-Path -LiteralPath $dest)) {[IO.File]::Copy($item.FullName,$dest,$false)}
        if ((Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -cne $digest -or (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash -cne $digest) {throw 'Prior evidence archive verification failed'}
        # Current file remains intact until successful atomic replacement. Move only
        # verified recognized legacy/failure files, never an unknown temp or unrelated file.
        if ($item.Name -ne 'compatibility.json') {Assert-PlainPath $item.FullName; [IO.File]::Delete($item.FullName)}
    }
}
function Get-PlainFiles([string]$Folder) {
    Assert-PlainPath $Folder
    foreach ($item in Get-ChildItem -LiteralPath $Folder -Force) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Reparse point refused: $($item.FullName)" }
        if ($item.PSIsContainer) { Get-PlainFiles $item.FullName } else { $item }
    }
}
function Test-OwnedTree([string]$Folder) {
    Assert-PlainPath $Folder
    $marker=Join-Path $Folder 'tectra-install.json'
    Assert-PlainPath $marker
    if (!(Test-Path -LiteralPath $marker -PathType Leaf)) { throw "Unowned extension refused: $Folder" }
    if ((Get-Item -LiteralPath $marker).Length -gt 1048576) {throw 'Oversized ownership marker'}
    $meta=Get-Content -LiteralPath $marker -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($meta.product -cne $Product -or $meta.extension -cne $Identity -or [string]$meta.version -notmatch '^\d+\.\d+\.\d+$') { throw 'Incorrect product identity or version' }
    $map=@{}
    foreach ($entry in $meta.files) {
        $rel=[string]$entry.path
        if ($rel -notmatch '^[^/\\:]+(/[^/\\:]+)*$' -or ($rel.Split('/') | Where-Object {$_ -in '.', '..' -or $_ -match '[. ]$|[<>"|?*]|^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)'})) { throw 'Invalid inventory path' }
        if ($map.ContainsKey($rel) -or $rel -eq 'tectra-install.json' -or $entry.sha256 -notmatch '^[a-f0-9]{64}$') { throw 'Invalid inventory entry' }
        $map[$rel]=$entry.sha256
        $p=Join-Path $Folder ($rel.Replace('/',[IO.Path]::DirectorySeparatorChar)); Assert-PlainPath $p
        if (!(Test-Path -LiteralPath $p -PathType Leaf) -or (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash -ine $entry.sha256) { throw "Checksum mismatch: $rel" }
    }
    $requiredPaths=@('resources/modules.json','resources/presets/famagusta.json','resources/ui/Studio.xaml','resources/ui/Theme.xaml','lib/tectra_roof/ui/application.py','lib/tectra_roof/ui/window.py')
    foreach ($button in @('Open Roof Studio','System Manager','Run Diagnostics','Settings')) {
        foreach ($file in @('script.py','bundle.yaml','icon.png')) {$requiredPaths+=('TECTRA Roof Studio.tab/Roof Studio.panel/'+$button+'.pushbutton/'+$file)}
    }
    foreach ($required in $requiredPaths) {if (!$map.ContainsKey($required)) {throw 'Required inventory missing'}}
    foreach ($f in Get-PlainFiles $Folder) {
        $rel=$f.FullName.Substring($Folder.TrimEnd([IO.Path]::DirectorySeparatorChar).Length+1).Replace([IO.Path]::DirectorySeparatorChar,'/')
        if ($rel -eq 'tectra-install.json') {continue}
        # pyRevit may create bytecode caches; never copy them to new installs.
        if ($rel -match '(^|/)__pycache__/[^/]+\.pyc$' -or $rel -match '\.pyc$') {continue}
        if (!$map.ContainsKey($rel)) {throw "Unexpected file: $rel"}
    }
    return $meta
}
function Find-PyRevitCli {
    $cmd=Get-Command pyrevit.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) {Assert-PlainPath $cmd.Source; return $cmd.Source}
    # Official full installer layout and CLI installer layout (no Revit path).
    foreach ($base in @($env:APPDATA,$env:ProgramFiles,${env:ProgramFiles(x86)},$env:LOCALAPPDATA)) {
        if (!$base) {continue}
        foreach ($name in @('pyRevit-Master','pyRevit CLI')) {
            $candidate=Join-Path (Join-Path $base $name) 'bin/pyrevit.exe'
            if (Test-Path -LiteralPath $candidate -PathType Leaf) {Assert-PlainPath $candidate; return $candidate}
        }
    }
    return $null
}
function Normalize-Roots($Paths) {
    $roots=@()
    foreach ($raw in $Paths) {
        if ($raw -isnot [string] -or !$raw.Trim()) {throw 'Invalid registered extension root'}
        if (![IO.Path]::IsPathRooted($raw.Trim().Trim('"')) -or ($env:OS -eq 'Windows_NT' -and $raw.Trim().Trim('"') -notmatch '^[A-Za-z]:[\\/]')) {throw 'Relative registered root refused'}
        $p=[IO.Path]::GetFullPath($raw.Trim().Trim('"'))
        $p=$p.TrimEnd([IO.Path]::DirectorySeparatorChar,[IO.Path]::AltDirectorySeparatorChar)
        if (!$p -or $p -eq [IO.Path]::GetPathRoot($p).TrimEnd([IO.Path]::DirectorySeparatorChar)) {throw 'Drive root refused'}
        if ($p -match '(?i)(^|[\\/])[^\\/]+\.extension([\\/]|$)|[\\/]\.tectra-roofstudio-deployment([\\/]|$)') {throw 'Extension or deployment subdirectory refused as root'}
        Assert-PlainPath $p
        if (!(Test-Path -LiteralPath $p -PathType Container)) {Write-Warning "Unavailable registered root skipped: $p"; continue}
        if ($p -notin $roots) {$roots+= $p}
    }
    return $roots
}
function Parse-EnvRoots($Lines) {
    $reading=$false; $roots=@(); $seenDefault=$false; $seenCustom=$false
    foreach ($line in $Lines) {
        $s=([string]$line).Trim()
        if ($s -match '^==>\s*(Default Extension Search Path|Extension Search Paths)\s*:?[ ]*$') {
            $reading=$true; if ($Matches[1] -eq 'Default Extension Search Path') {$seenDefault=$true} else {$seenCustom=$true}; continue
        }
        if ($s.StartsWith('==>')) {$reading=$false; continue}
        if ($reading -and $s.Trim('"') -match '^\\\\') {throw 'Network extension root requires independent review'}
        if ($reading -and $s.Trim('"') -match '^[A-Za-z]:\\') {$roots+= $s.Trim('"')}
    }
    if (!$seenDefault -or !$seenCustom -or !$roots.Count) {throw 'CLI extension paths unavailable or unrecognized'}
    return $roots
}
function Read-ConfigRoots([string]$Config,[string]$DefaultRoot) {
    Assert-PlainPath $Config
    if (!(Test-Path -LiteralPath $Config -PathType Leaf) -or (Get-Item -LiteralPath $Config).Length -gt 1048576) {throw 'Invalid configuration file'}
    $core=$false; $found=$false; $values=@(); $seenCore=$false
    foreach ($line in Get-Content -LiteralPath $Config -Encoding UTF8) {
        if ($line -match '^\s*[;#]' -or !$line.Trim()) {continue}
        if ($line -match '^\s*\[([^\]]+)\]\s*(?:[;#].*)?$') {
            $core=$Matches[1].Trim() -ieq 'core'
            if ($core -and $seenCore) {throw 'Ambiguous core configuration section'}
            if ($core) {$seenCore=$true}; continue
        }
        if ($line -match '^\s*\[') {throw 'Invalid configuration section'}
        if ($core -and $line -match '^\s*userextensions(?:\s|=|:|$)' -and $line -notmatch '^\s*userextensions\s*=') {throw 'Unsupported userextensions format'}
        if ($core -and $line -match '^\s*userextensions\s*=\s*(.*)$') {
            if ($found) {throw 'Ambiguous userextensions configuration'}
            $found=$true; $json=$Matches[1].Trim()
            if ($json.Length -gt 65536) {throw 'Invalid userextensions value'}
            if (!$json.StartsWith('[') -or !$json.EndsWith(']')) {throw 'Unsupported userextensions format'}
            # Restrict input to an actual JSON array of strings before wrapping;
            # this prevents property injection, nested arrays, null and numbers.
            $stringPattern='"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9A-Fa-f]{4}))*"'
            if ($json -cnotmatch ('\A\s*\[\s*(?:'+$stringPattern+'(?:\s*,\s*'+$stringPattern+')*)?\s*\]\s*\z')) {throw 'Invalid userextensions value'}
            # Windows PowerShell 5.1 emits top-level JSON arrays differently from
            # newer engines. Parse a scalar object, inspect its array property.
            try {$parsed=ConvertFrom-Json -InputObject ('{"tectra_roots":'+$json+'}') -ErrorAction Stop} catch {throw 'Malformed userextensions JSON'}
            if ($null -eq $parsed -or $parsed.tectra_roots -isnot [System.Array]) {throw 'Invalid userextensions value'}
            foreach ($value in $parsed.tectra_roots) {
                if ($value -isnot [string] -or [string]::IsNullOrWhiteSpace($value) -or $value -match '[\x00-\x1f"]' -or $value.Trim() -cne $value) {throw 'Invalid userextensions value'}
                $values+= $value
            }
        }
    }
    if (!$found) {throw 'No explicit custom root setting in config'}
    return @($DefaultRoot)+$values
}
function Get-ConfirmedConfigRoots([string]$Config,[string]$DefaultRoot,[scriptblock]$ConfirmRoots) {
    $roots=@(Normalize-Roots (Read-ConfigRoots $Config $DefaultRoot))
    if (!$roots.Count) {throw 'No available configured extension roots'}
    Write-Host 'Read-only configuration fallback. Confirm ALL active roots against pyRevit Settings:'
    $roots | ForEach-Object {Write-Host $_}
    if ((& $ConfirmRoots) -cne 'CONFIRM') {throw 'Configured roots not confirmed'}
    return $roots
}
function Read-CliEnvironment([string]$Cli) {
    $child=Invoke-OwnedChild $Cli @('env') 30000
    $detail=New-ChildEvidence $child
    try {Assert-ChildSuccess $child; if ($child.OutputTruncated) {throw 'CLI discovery output exceeded safe limit'}; $detail.validation='PASS'; return ($child.Stdout -split "`r?`n")}
    catch {$detail.validation='FAIL'; throw}
    finally {if ($script:ActiveDeploymentEvidence) {$script:ActiveDeploymentEvidence.discovery_processes+=@($detail)}}
}

function Get-RegisteredRoots {
    $cli=Find-PyRevitCli; $cliHash=''; $configHash=''; $config=$null; $default=$null
    if ($cli) {try {$cliHash=(Get-FileHash -LiteralPath $cli -Algorithm SHA256).Hash} catch {$cliHash='unavailable'; Write-Warning 'CLI identity unavailable; use confirmed configuration or manual fallback.'}}
    if ($env:APPDATA) {
        $config=Join-Path $env:APPDATA 'pyRevit/pyRevit_config.ini'; $default=Join-Path $env:APPDATA 'pyRevit/Extensions'
        Assert-PlainPath $config
        if (Test-Path -LiteralPath $config -PathType Leaf) {$configHash=(Get-FileHash -LiteralPath $config -Algorithm SHA256).Hash}
    }
    $baseSignature=($cli+'|'+$cliHash+'|'+$config+'|'+$configHash)
    if ($cli -and $cliHash -ne 'unavailable' -and (Get-Command Invoke-OwnedChild -ErrorAction SilentlyContinue)) {
        try {
            $lines=Read-CliEnvironment $cli; $roots=@(Normalize-Roots (Parse-EnvRoots $lines))
            if ($roots.Count) {$script:DiscoverySignature='cli|'+$baseSignature; return $roots}
        } catch {Write-Warning 'CLI discovery unavailable; attempting confirmed configuration fallback.'}
    }
    if ($configHash) {
        try {
            $roots=@(Get-ConfirmedConfigRoots $config $default {Read-Host 'Type CONFIRM only if these are all active roots'})
            if ((Get-FileHash -LiteralPath $config -Algorithm SHA256).Hash -cne $configHash) {throw 'Configuration changed during discovery'}
            $script:DiscoverySignature='config|'+$baseSignature; return $roots
        } catch {
            if ($_.Exception.Message -cne 'No explicit custom root setting in config') {throw}
            Write-Warning 'No explicit custom root setting in config; confirm the complete active root list manually.'
        }
    }
    if ($script:ManualRoots -and $script:ManualSignature -ceq $baseSignature) {
        $roots=@(Normalize-Roots $script:ManualRoots)
        if ($roots.Count -ne $script:ManualRoots.Count) {throw 'Manual registered root disappeared'}
        Write-Host 'Reconfirm that this complete root list is still registered in pyRevit Settings:'; $roots|ForEach-Object {Write-Host $_}
    } else {
        Write-Host 'Open pyRevit Settings > Custom Extension Directories. Enter ALL existing registered roots, one per line (include the default extension root if active). Blank line finishes.'
        $entered=@(); while ($true) {$value=Read-Host 'Registered root'; if (!$value.Trim()) {break}; $entered+=$value}
        $roots=@(Normalize-Roots $entered)
        if (!$roots.Count -or $roots.Count -ne $entered.Count) {throw 'No confirmed registered destination list; nothing installed'}
    }
    if ((Read-Host 'Type CONFIRM if this is the complete active root list') -cne 'CONFIRM') {throw 'No confirmed registered destination list; nothing installed'}
    $script:ManualRoots=@($roots); $script:ManualSignature=$baseSignature; $script:DiscoverySignature='manual|'+$baseSignature
    return $roots
}
function Choose-Root($Roots,[string]$Action) {
    $existing=@($Roots | Where-Object {Test-Path -LiteralPath (Join-Path $_ $Identity)})
    $interrupted=@($Roots | Where-Object {Test-Path -LiteralPath (Join-Path $_ '.tectra-roofstudio-deployment/active.json')})
    if ($existing.Count -gt 1 -or $interrupted.Count -gt 1) {throw 'Duplicate installations or multiple recovery journals; stop for independent review.'}
    if ($interrupted.Count) {
        if ($Action -ne 'recover') {throw 'Interrupted deployment detected. Run RECOVER.bat before reloading.'}
        if ($existing.Count -and $existing[0] -ne $interrupted[0]) {throw 'Conflicting live installation and recovery root; no action taken'}
        return $interrupted[0]
    }
    if ($Action -eq 'recover') {throw 'No pending deployment journal'}
    if ($existing.Count -eq 1) {return $existing[0]}
    if ($Action -in 'rollback','update') {throw 'No owned installed extension found.'}
    if ($Roots.Count -eq 1) {return $Roots[0]}
    for ($i=0;$i -lt $Roots.Count;$i++) {Write-Host "[$($i+1)] $($Roots[$i])"}
    $n=0; if (![int]::TryParse((Read-Host 'Select registered destination number'),[ref]$n) -or $n -lt 1 -or $n -gt $Roots.Count) {throw 'No valid destination selected.'}
    return $Roots[$n-1]
}
function Marker-Digest([string]$Folder) {
    Assert-PlainPath $Folder
    $marker=Join-Path $Folder 'tectra-install.json'; Assert-PlainPath $marker
    if (!(Test-Path -LiteralPath $marker -PathType Leaf)) {throw 'Ownership marker missing'}
    return (Get-FileHash -LiteralPath $marker -Algorithm SHA256).Hash.ToLowerInvariant()
}
# A007/ISS-034: verify the specific identity, not merely a valid TECTRA tree.
# The additional checks narrow the TOCTOU window; they do not claim handle-based isolation.
function Assert-VerifiedTreeIdentity([string]$Folder,[string]$ExpectedDigest) {
    if ($ExpectedDigest -cnotmatch '^[a-f0-9]{64}$') {throw 'Expected tree identity invalid'}
    Assert-PlainPath $Folder
    if ((Marker-Digest $Folder) -cne $ExpectedDigest) {throw 'Verified tree identity changed'}
    $meta=Test-OwnedTree $Folder
    if ((Marker-Digest $Folder) -cne $ExpectedDigest) {throw 'Verified tree identity changed'}
    return $meta
}
function Copy-VerifiedTree([string]$InputTree,[string]$Stage,[string]$ExpectedDigest='') {
    if (!$ExpectedDigest) {$ExpectedDigest=Marker-Digest $InputTree}
    $meta=Assert-VerifiedTreeIdentity $InputTree $ExpectedDigest; Assert-PlainPath $Stage
    if (Test-Path -LiteralPath $Stage) {throw 'Stage already exists'}
    [IO.Directory]::CreateDirectory($Stage) | Out-Null
    foreach ($entry in $meta.files) {
        $rel=$entry.path.Replace('/',[IO.Path]::DirectorySeparatorChar); $dst=Join-Path $Stage $rel
        [IO.Directory]::CreateDirectory((Split-Path -Parent $dst)) | Out-Null
        $src=Join-Path $InputTree $rel; Assert-PlainPath $src; Assert-PlainPath $dst
        [IO.File]::Copy($src,$dst,$false)
    }
    $src=Join-Path $InputTree 'tectra-install.json'; $dst=Join-Path $Stage 'tectra-install.json'; Assert-PlainPath $src; Assert-PlainPath $dst
    [IO.File]::Copy($src,$dst,$false)
    $null=Assert-VerifiedTreeIdentity $Stage $ExpectedDigest
    $null=Assert-VerifiedTreeIdentity $InputTree $ExpectedDigest
    return $meta
}
function Write-Journal([string]$Journal,$Record,[string]$State) {
    $Record.state=$State
    Write-AtomicText $Journal ($Record | ConvertTo-Json -Depth 5)
}
function Read-Journal([string]$Journal) {
    Assert-PlainPath $Journal
    if (!(Test-Path -LiteralPath $Journal -PathType Leaf) -or (Get-Item -LiteralPath $Journal).Length -gt 65536) {throw 'Invalid recovery journal; no destructive operation allowed'}
    $r=Get-Content -LiteralPath $Journal -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($r.schema -ne 1 -or $r.product -cne $Product -or [string]$r.id -notmatch '^[a-f0-9]{32}$' -or [string]$r.new_digest -notmatch '^[a-f0-9]{64}$' -or $r.has_old -isnot [bool] -or ($r.has_old -and [string]$r.old_digest -notmatch '^[a-f0-9]{64}$') -or $r.state -notin @('copy_pending','staged','backup_pending','backup_moved','replace_pending','live_moved','verified','recovering','recovered')) {throw 'Invalid recovery journal; no destructive operation allowed'}
    return $r
}
function Complete-VerifiedJournal([string]$Journal,$Record) {
    # Active journal must be durably verified before retirement. Only compact exact
    # same-operation valid prior records; never prune active recovery or backup trees.
    $current=Read-Journal $Journal
    if ($current.state -cne 'verified' -or $current.id -cne $Record.id -or $current.new_digest -cne $Record.new_digest -or $current.old_digest -cne $Record.old_digest -or $current.has_old -ne $Record.has_old) {throw 'Journal final identity mismatch'}
    Remove-Item -LiteralPath $Journal
    try {
        $folder=Split-Path -Parent $Journal; $leaf=Split-Path -Leaf $Journal
        $matching=@(Get-ChildItem -LiteralPath $folder -File -Force | Where-Object {$_.Name -cmatch ('^'+[regex]::Escape($leaf)+'\.previous-[a-f0-9]{32}$')} | ForEach-Object {
            try {
                $prior=Read-Journal $_.FullName
                if ($prior.id -ceq $Record.id -and $prior.new_digest -ceq $Record.new_digest -and $prior.old_digest -ceq $Record.old_digest -and $prior.has_old -eq $Record.has_old -and $prior.state -cin @('copy_pending','staged','backup_pending','backup_moved','replace_pending','live_moved')) {$_}
            } catch {Write-Warning 'Unrecognized journal history retained'}
        } | Sort-Object LastWriteTimeUtc,Name -Descending)
        # Keep two most recent validated snapshots of this completed operation.
        foreach ($item in @($matching | Select-Object -Skip 2)) {
            if (Test-Path -LiteralPath $Journal) {throw 'New active journal appeared; retention stopped'}
            $prior=Read-Journal $item.FullName
            if ($prior.id -cne $Record.id -or $prior.new_digest -cne $Record.new_digest -or $prior.old_digest -cne $Record.old_digest -or $prior.has_old -ne $Record.has_old -or $prior.state -cnotin @('copy_pending','staged','backup_pending','backup_moved','replace_pending','live_moved')) {throw 'Journal history changed; retention stopped'}
            Assert-PlainPath $item.FullName; [IO.File]::Delete($item.FullName)
        }
    } catch {Write-Warning 'Completed journal retention degraded; remaining evidence preserved'}
}
function Recover-Deployment([string]$Root,[string]$Journal) {
    # Derive all paths from the validated root and operation ID, never trust journal paths.
    $r=Read-Journal $Journal; $work=Split-Path -Parent $Journal; $target=Join-Path $Root $Identity
    $old=Join-Path $work ('backup-'+$r.id); $stage=Join-Path $work ('stage-'+$r.id); $quarantine=Join-Path $work ('quarantine-'+$r.id)
    foreach ($p in @($target,$old,$stage,$quarantine)) {Assert-PlainPath $p}
    if ($r.state -eq 'copy_pending') {
        # No live rename is authorized before the staged journal transition.
        if ($r.has_old) {$null=Test-OwnedTree $target; if ((Marker-Digest $target) -cne $r.old_digest) {throw 'Prior version changed during staging'}}
        elseif (Test-Path -LiteralPath $target) {throw 'Unexpected live target during staging; preserved'}
        if (Test-Path -LiteralPath $old) {throw 'Unexpected backup during staging; preserved'}
        # Preserve partial stage for review; do not recursively delete unknown contents.
        Write-Journal $Journal $r 'recovered'; Remove-Item -LiteralPath $Journal
        return 'Staging interrupted; live installation unchanged; stage retained'
    }
    if ($r.state -eq 'verified') {
        $null=Test-OwnedTree $target
        if ((Marker-Digest $target) -cne $r.new_digest) {throw 'Verified target changed; review required'}
        Remove-Item -LiteralPath $Journal; return 'Verified completed deployment finalized'
    }
    if ($r.has_old) {
        if (!(Test-Path -LiteralPath $old)) {
            # Crash before the old version moved, or recovery already restored it.
            $null=Test-OwnedTree $target
            if ((Marker-Digest $target) -cne $r.old_digest) {throw 'Prior version not located; review required'}
            Remove-Item -LiteralPath $Journal; return 'Prior installation remains intact'
        }
        $null=Test-OwnedTree $old
        if ((Marker-Digest $old) -cne $r.old_digest) {throw 'Backup identity differs from journal'}
    }
    if (Test-Path -LiteralPath $target) {
        $digest=Marker-Digest $target
        if ($r.has_old -and $digest -ceq $r.old_digest) {
            $oldHealthy=$false; try {$null=Test-OwnedTree $target; $oldHealthy=$true} catch {}
            if ($oldHealthy) {Remove-Item -LiteralPath $Journal; return 'Prior installation already restored'}
            if ($digest -cne $r.new_digest) {throw 'Prior live tree is invalid; preserved for review'}
        }
        if ($digest -cne $r.new_digest) {throw 'Live ownership cannot be established; backup preserved; review required'}
        # Do not move an unsafe/reparse tree, even if its marker is recognizable.
        $null=@(Get-PlainFiles $target)
        if (Test-Path -LiteralPath $quarantine) {throw 'Quarantine already exists; no overwrite'}
        Write-Journal $Journal $r 'recovering'
        Assert-PlainPath $target; Assert-PlainPath $quarantine
        if ((Marker-Digest $target) -cne $r.new_digest -or (Test-Path -LiteralPath $quarantine)) {throw 'Recovery move identity changed'}
        $null=@(Get-PlainFiles $target)
        [IO.Directory]::Move($target,$quarantine)
    }
    if ($r.has_old) {
        # Copy backup so a verified backup is still available after recovery.
        $restore=Join-Path $work ('restore-'+[Guid]::NewGuid().ToString('N'))
        $null=Copy-VerifiedTree $old $restore $r.old_digest
        $null=Assert-VerifiedTreeIdentity $restore $r.old_digest
        Assert-PlainPath $target
        if (Test-Path -LiteralPath $target) {throw 'Live path occupied during recovery'}
        [IO.Directory]::Move($restore,$target)
        $null=Test-OwnedTree $target
        if ((Marker-Digest $target) -cne $r.old_digest) {throw 'Restored installation failed verification'}
    }
    if (!$r.has_old -and (Test-Path -LiteralPath $target)) {throw 'Fresh recovery did not verify expected absence'}
    Write-Journal $Journal $r 'recovered'; Remove-Item -LiteralPath $Journal
    return 'Recovery completed; backups and quarantine retained'
}
function Invoke-Deployment([string]$Root,[string]$Action,[string]$InputSource,[scriptblock]$TestHook=$null) {
    if ($Action -notin @('install','update','rollback','recover')) {throw 'Unsupported deployment action'}
    # TestHook is only supplied by the isolated fixture harness; BAT has no fault-injection argument.
    $normalized=@(Normalize-Roots @($Root)); if ($normalized.Count -ne 1) {throw 'Invalid destination root'}; $Root=$normalized[0]
    $target=Join-Path $Root $Identity; Assert-PlainPath $target
    $work=Join-Path $Root '.tectra-roofstudio-deployment'; Assert-PlainPath $work
    [IO.Directory]::CreateDirectory($work) | Out-Null
    $journal=Join-Path $work 'active.json'; Assert-PlainPath $journal
    if ($Action -eq 'recover') {return Recover-Deployment $Root $journal}
    if (Test-Path -LiteralPath $journal) {throw 'Run RECOVER.bat before another deployment'}
    $hasTarget=Test-Path -LiteralPath $target
    if ($hasTarget) {$null=Test-OwnedTree $target}
    if ($Action -in 'update','rollback' -and !$hasTarget) {throw 'No owned installation to update or roll back'}
    if ($Action -eq 'rollback') {
        $backups=@(Get-ChildItem -LiteralPath $work -Directory | Where-Object {$_.Name -match '^backup-[a-f0-9]{32}$'} | Sort-Object LastWriteTimeUtc -Descending)
        if (!$backups.Count) {throw 'No rollback backup available'}
        $InputSource=$backups[0].FullName
    }
    if ([IO.Path]::GetFullPath($InputSource) -ieq [IO.Path]::GetFullPath($target)) {throw 'Do not install from the live extension'}
    $null=Test-OwnedTree $InputSource
    $sourceFull=[IO.Path]::GetFullPath($InputSource).TrimEnd([IO.Path]::DirectorySeparatorChar)
    if ($sourceFull.StartsWith($target+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase) -or $target.StartsWith($sourceFull+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) {throw 'Source and target overlap'}
    $id=[Guid]::NewGuid().ToString('N'); $stage=Join-Path $work ('stage-'+$id); $old=Join-Path $work ('backup-'+$id)
    $oldDigest=$null; if ($hasTarget) {$oldDigest=Marker-Digest $target}
    $record=[pscustomobject]@{schema=1;product=$Product;id=$id;new_digest=(Marker-Digest $InputSource);old_digest=$oldDigest;has_old=[bool]$hasTarget;state='staged'}
    Write-Journal $journal $record 'copy_pending'
    try {
        $meta=Copy-VerifiedTree $InputSource $stage $record.new_digest
        if ((Marker-Digest $stage) -cne $record.new_digest) {throw 'Stage manifest mismatch'}
        Write-Journal $journal $record 'staged'
        if ($hasTarget) {
            Write-Journal $journal $record 'backup_pending'; $null=Assert-VerifiedTreeIdentity $target $record.old_digest
            Assert-PlainPath $old
            if (Test-Path -LiteralPath $old) {throw 'Backup destination occupied unexpectedly'}
            [IO.Directory]::Move($target,$old)
            [IO.Directory]::SetLastWriteTimeUtc($old,[DateTime]::UtcNow)
            Write-Journal $journal $record 'backup_moved'; $null=Test-OwnedTree $old; if ((Marker-Digest $old) -cne $record.old_digest) {throw 'Backup identity differs from journal'}
        }
        Write-Journal $journal $record 'replace_pending'
        $null=Assert-VerifiedTreeIdentity $stage $record.new_digest
        Assert-PlainPath $target
        if (Test-Path -LiteralPath $target) {throw 'Live destination occupied unexpectedly'}
        [IO.Directory]::Move($stage,$target)
        Write-Journal $journal $record 'live_moved'
        if ($TestHook) {& $TestHook $target}
        $null=Test-OwnedTree $target
        if ((Marker-Digest $target) -cne $record.new_digest) {throw 'Final manifest mismatch'}
        Write-Journal $journal $record 'verified'; Complete-VerifiedJournal $journal $record
        return "Deployment verified: $($meta.version)"
    } catch {
        $originalRecord=$_
        try {$outcome=Recover-Deployment $Root $journal; $originalRecord.Exception.Data['tectra_recovery']=$outcome; Write-Warning $outcome} catch {$originalRecord.Exception.Data['tectra_recovery']='blocked'; Write-Warning 'Automatic recovery blocked. Preserve the journal and backups; finish any active TECTRA command or close its window, then use RECOVER.bat after management review. Keep Revit and your project open.'}
        throw $originalRecord
    }
}
function New-PreflightEvidence([string]$Action) {
    return [pscustomobject]@{schema=1;product=$Product;version='0.2.6';run_id=[Guid]::NewGuid().ToString('N');mode=$Action;status='started';stage='environment';timestamp_utc=[DateTime]::UtcNow.ToString('o');powershell=$PSVersionTable.PSVersion.ToString();dotnet=[Environment]::Version.ToString();payload='not checked';discovery='not checked';installation='not attempted';fixture_results=@();workflow_probe='not attempted';workflow_results=@();installed_version='';installed_marker_sha256='';fixture_process=$null;workflow_process=$null;discovery_processes=@();fixture_failure=$null;workflow_failure=$null;fixture_exit_code=$null;workflow_exit_code=$null;reporting='normal';native_process=$null;native_regression='not attempted';native_results=@();recovery_expected='';recovery_verified=''}
}
function Save-PreflightEvidence([string]$Path,$Evidence,[switch]$Compact) {
    $json=$Evidence | ConvertTo-Json -Depth 10
    if ([Text.Encoding]::UTF8.GetByteCount($json) -gt 262144) {throw 'Evidence exceeds safe report limit'}
    Write-AtomicText $Path $json -Compact:$Compact
}
function Convert-SafeFailure($Value) {
    if (!$Value) {return $null}
    # Only public system exception types, exact fixed error codes and bounded numeric data.
    $safe=[ordered]@{}
    foreach ($key in @('exception_type','inner_exception_type')) {
        $v=$Value.$key; if ($v -is [string] -and $v -cmatch '^System\.[A-Za-z0-9_.]{1,100}$') {$safe[$key]=$v}
    }
    if ($Value.line -is [int] -and $Value.line -ge 0 -and $Value.line -le 100000) {$safe.line=$Value.line}
    if ($Value.error_code -is [string] -and $Value.error_code -match '^-?[0-9]{1,10}$') {$safe.error_code=$Value.error_code}
    $mapping=@{
        'CONFIG_ROOT_VALUE'='Invalid userextensions value'
        'CONFIG_JSON_MALFORMED'='Malformed userextensions JSON'
        'CONFIG_ROOT_FORMAT'='Unsupported userextensions format'
        'CONFIG_DUPLICATE_KEY'='Ambiguous userextensions configuration'
        'CONFIG_DUPLICATE_SECTION'='Ambiguous core configuration section'
        'CONFIG_SECTION'='Invalid configuration section'
        'CONFIG_FILE'='Invalid configuration file'
        'REPORT_READBACK'='Atomic report readback failed'
        'CONFIG_ROOT_MISSING'='No explicit custom root setting in config'
        'CONFIG_ROOT_UNAVAILABLE'='No available configured extension roots'
        'CONFIG_NOT_CONFIRMED'='Configured roots not confirmed'
        'CONFIG_RELATIVE_ROOT'='Relative registered root refused'
        'CONFIG_INVALID_ROOT'='Invalid registered extension root'
        'CONFIG_DRIVE_ROOT'='Drive root refused'
        'CONFIG_NESTED_ROOT'='Extension or deployment subdirectory refused as root'
        'FIXTURE_FAILED'='Mandatory installer fixture failed or was skipped'
        'FIXTURE_INCOMPLETE'='Mandatory installer fixtures did not complete'
        'FIXTURE_RESULT_MISSING'='Missing or invalid fixture result'
        'FIXTURE_STALE'='Fixture evidence is stale or invalid'
        'CHILD_PROCESS_FAILED'='Child process execution or exit verification failed'
        'FIXTURE_DUPLICATE'='Unexpected or duplicate fixture result'
        'WORKFLOW_FAILED'='Mandatory full workflow safety probe failed or incomplete'
        'WORKFLOW_RESULT_MISSING'='Full workflow probe evidence missing'
        'DISCOVERY_TEST_FAILED'='Destination discovery fixture failure'
        'REPORT_ARCHIVE_LIMIT'='Prior compatibility report exceeds safe archive limit'
        'REPORT_ARCHIVE_INTEGRITY'='Prior evidence archive verification failed'
        'REPORT_ARCHIVE_PATH'='Evidence archive requires TECTRA RoofStudio report directory'
        'CONFIG_EMPTY_TEST'='Empty array lost default root'
        'CONFIG_ARRAY_TEST'='JSON array lost element or order'
        'CONFIG_DUPLICATE_TEST'='Duplicate roots not normalized'
        'CONFIG_ESCAPE_TEST'='Escaped Windows paths decoded incorrectly'
        'CONFIG_FALLBACK_TEST'='Fallback lost custom root'
        'CONFIG_DIAGNOSTIC_TEST'='Actionable config failure not retained'
        'CONFIG_PRIVACY_TEST'='Private exception leaked'
        'WORKFLOW_DEPLOY_FAILED'='Full isolated workflow returned failure'
        'WORKFLOW_NOT_VERIFIED'='Full workflow did not verify installation'
        'WORKFLOW_EVIDENCE_INVALID'='Repeated preflight evidence incorrect'
        'WORKFLOW_DIAGNOSTIC_INVALID'='Configuration failure reason not retained'
        'WORKFLOW_RETENTION_INVALID'='Expected one current failure report'
        'WORKFLOW_NESTED_FAILURE_INVALID'='Nested workflow diagnostic lost actual failure'
        'REPORT_ARCHIVE_TEST'='Previous report not preserved'
        'REPORT_INCIDENT_TEST'='Failure incident not archived'
        'REPORT_CURRENT_TEST'='Prior failure remains in current report folder'
        'REPORT_COMPACTION_TEST'='Redundant stage backups retained'
        'REPORT_UNKNOWN_TEMP_TEST'='Unknown temp file deleted'
        'REPORT_CURRENT_OPERATION_TEST'='Current operation missing'
        'INSTALL_UNKNOWN'='Operation failed; raw message withheld from exported evidence.'
        'INSTALL_PATH'='Invalid report or deployment path'
        'INSTALL_ACCESS'='File locked or access denied'
        'INSTALL_INTEGRITY'='Payload or identity validation failed'
        'INSTALL_FIXTURE'='Mandatory fixture execution or validation failed'
        'INSTALL_DISCOVERY'='Destination discovery or confirmation failed'
        'INSTALL_RECOVERY'='Deployment recovery requires inspection'
    }
    $id=$Value.error_id
    if ($id -is [string] -and $mapping.ContainsKey($id)) {$safe.error_id=$id; $safe.reason=$mapping[$id]}
    return [pscustomobject]$safe
}
function Convert-SafeCase($Case,[string[]]$Names,[switch]$Workflow) {
    if ($Case.name -isnot [string] -or $Case.status -isnot [string] -or $Case.name -cnotin $Names -or $Case.status -cnotin @('PASS','FAIL','SKIP')) {throw 'Unexpected or duplicate fixture result'}
    $row=[ordered]@{name=$Case.name;status=$Case.status}
    if ($Case.status -ceq 'FAIL') {
        $row.failure=Convert-SafeFailure $Case.failure
        if ($Workflow -and $Case.probe_context) {
            $ctx=$Case.probe_context; $nested=[ordered]@{}
            if ($ctx.operation_id -is [string] -and $ctx.operation_id -cmatch '^[a-f0-9]{32}$') {$nested.operation_id=$ctx.operation_id}
            if ($ctx.stage -cin @('environment','payload','fixtures','native','workflow','discovery','revalidate','deployment','completed')) {$nested.stage=$ctx.stage}
            $nested.failure=Convert-SafeFailure $ctx.failure; $nested.fixture_failure=Convert-SafeFailure $ctx.fixture_failure
            if ($ctx.fixture_exit_code -is [int]) {$nested.fixture_exit_code=$ctx.fixture_exit_code}
            if ($ctx.live_deployment_attempted -is [bool]) {$nested.live_deployment_attempted=$ctx.live_deployment_attempted}
            $nested.failed_fixtures=@($ctx.failed_fixtures | Select-Object -First 36 | Where-Object {$_.name -cin $MandatoryCases -and $_.status -cin @('FAIL','SKIP')} | ForEach-Object {Convert-SafeCase $_ $MandatoryCases})
            $row.probe_context=[pscustomobject]$nested
        }
    }
    return [pscustomobject]$row
}
function Assert-LiveReleaseReadiness([string]$Root) {
    $releasePath=Join-Path $Root 'releases/RELEASE_MANIFEST.json'; $assignmentPath=Join-Path $Root 'project/CURRENT_ASSIGNMENT.json'
    foreach ($path in @($releasePath,$assignmentPath)) {Assert-PlainPath $path; if (!(Test-Path -LiteralPath $path -PathType Leaf) -or (Get-Item -LiteralPath $path).Length -gt 262144) {throw 'Release readiness metadata missing or oversized'}}
    $release=Get-Content -LiteralPath $releasePath -Raw -Encoding UTF8 | ConvertFrom-Json
    $assignment=Get-Content -LiteralPath $assignmentPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($release.product -cne 'TECTRA Roof Studio' -or $release.phase -cne '01' -or $release.status -cnotin @('release_candidate','approved') -or $release.installation_authorized -isnot [bool] -or !$release.installation_authorized -or $assignment.release_version -cne $release.version -or $assignment.id -cne $release.assignment_id -or $assignment.conditions.no_installation -isnot [bool] -or $assignment.conditions.no_installation) {throw 'Development checkpoint: live installation and update are not authorized. Continue engineering; recovery remains available.'}
    # Future controlled candidate also needs independent, version-bound authorization in the ledger.
    $ledgerPath=Join-Path $Root 'project/MANAGEMENT_DECISIONS.json'; Assert-PlainPath $ledgerPath
    if (!(Test-Path -LiteralPath $ledgerPath -PathType Leaf) -or (Get-Item -LiteralPath $ledgerPath).Length -gt 262144) {throw 'Release authorization ledger unavailable'}
    $ledger=Get-Content -LiteralPath $ledgerPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $authorized=@($ledger | Where-Object {$_.id -ceq $assignment.id -and $_.authority -ceq 'independent_management' -and $_.phase -ceq $release.phase -and $_.release_version -ceq $release.version -and $_.decision -cin @('review','approve') -and $_.conditions.no_installation -is [bool] -and !$_.conditions.no_installation -and $_.installation_authorized -is [bool] -and $_.installation_authorized})
    $effective=@($ledger | Where-Object {$_.phase -ceq $release.phase -and $_.release_version -ceq $release.version -and $_.decision -cne 'authorize_next'})
    if ($authorized.Count -ne 1 -or !$effective.Count -or $effective[-1].id -cne $assignment.id) {throw 'Independent controlled installation authorization unavailable'}
}
function Write-WorkflowEvidence([string]$Path,$Evidence,[bool]$RecoveryAction,[bool]$ArchiveReady) {
    if (!$RecoveryAction) {Save-PreflightEvidence $Path $Evidence -Compact; return}
    if (!$ArchiveReady) {$Evidence.reporting='degraded'; return}
    try {Save-PreflightEvidence $Path $Evidence -Compact} catch {$Evidence.reporting='degraded'; Write-Warning 'Recovery reporting unavailable; recovery safety checks continue.'}
}
# Block ordinary launchers before loading any child runner or preflight code.
if (!$LibraryOnly -and $Mode -in 'install','update') {
    try {Assert-LiveReleaseReadiness $Package} catch {Write-Host $_.Exception.Message -ForegroundColor Red; exit 1}
}
# Recovery must not load or execute the unrelated fixture inventory or a damaged runner.
if ($LibraryOnly -or $Mode -in 'install','update') {
    . (Join-Path $PSScriptRoot 'ProcessRunner.ps1')
    . (Join-Path $PSScriptRoot 'Preflight.ps1')
} else {
    # Recovery discovery can use the confirmed config/manual path without the child runner.
    # Do not execute unrelated new-payload scripts on this entry path.
    Write-Host 'Recovery uses confirmed configuration or manual registered roots.'
}
function Invoke-DeploymentWorkflow([string]$Mode,[string]$LocalBase,[scriptblock]$Discover,[scriptblock]$Confirm,[bool]$IsolatedProbe=$false) {
$lock=$null; $log=$null; $evidence=$null; $evidencePath=$null; $local=$null; $root=$null; $liveAttempted=$false; $beforeDigest=$null; $verifiedDeployment=$false; $deploymentReturned=$false; $archiveReady=$false; $recoveryAction=$Mode -in 'recover','rollback'; $expectedRecoveryDigest=$null; $expectedAbsent=$false
try {
    if (!$IsolatedProbe -and !$recoveryAction) {Assert-LiveReleaseReadiness $Package}
    if (!$LocalBase) {throw 'LOCALAPPDATA unavailable'}
    if ($IsolatedProbe) {
        $probeRoot=Split-Path -Parent ([IO.Path]::GetFullPath($LocalBase)); Assert-PlainPath $probeRoot
        if ((Split-Path -Parent $probeRoot).TrimEnd([IO.Path]::DirectorySeparatorChar) -ine ([IO.Path]::GetTempPath()).TrimEnd([IO.Path]::DirectorySeparatorChar) -or (Split-Path -Leaf $probeRoot) -notmatch '^tectra-workflow-[a-f0-9]{32}$') {throw 'Isolated probe requires private temporary root'}
    }
    $local=Join-Path $LocalBase 'TECTRA/RoofStudio'; Assert-PlainPath $local
    [IO.Directory]::CreateDirectory($local) | Out-Null
    $log=Join-Path $local 'installation.log'; if (!$recoveryAction) {Assert-PlainPath $log}
    $lockPath=Join-Path $local 'deployment.lock'; Assert-PlainPath $lockPath
    try {$lock=[IO.File]::Open($lockPath,[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::ReadWrite,[IO.FileShare]::None)} catch {Write-Host 'Finish any active TECTRA command or close its window. Keep Revit and your project open.'; throw}
    # A007 generation can leave a durable blocker after an unresolved model transaction.
    # Do not replace extension files or silently remove the blocker during any deployment mode.
    $modelGuard=Join-Path $local 'a007-model-operation.json'; Assert-PlainPath $modelGuard
    if (Test-Path -LiteralPath $modelGuard) {throw 'Unresolved TECTRA model operation; independent recovery review required'}
    $evidencePath=Join-Path $local 'compatibility.json'
    $evidence=New-PreflightEvidence $Mode; $script:ActiveDeploymentEvidence=$evidence
    if ($recoveryAction) {
        try {Archive-PreviousEvidence $local; $archiveReady=$true} catch {$evidence.reporting='degraded'; Write-Warning 'Prior reporting unavailable; recovery safety checks continue.'}
    } else {Archive-PreviousEvidence $local; $archiveReady=$true}
    Write-WorkflowEvidence $evidencePath $evidence $recoveryAction $archiveReady
    if ($Mode -in 'install','update') {
        $sourceDigest=Invoke-Preflight $evidence $evidencePath $IsolatedProbe -Compact
        if (!$IsolatedProbe -and $evidence.workflow_probe -cne 'PASS') {throw 'Mandatory full workflow safety probe did not pass'}
    } else {$evidence.payload='not applicable to recovery/rollback'; $evidence.workflow_probe='not applicable to recovery/rollback'}
    $evidence.stage='discovery'; Write-WorkflowEvidence $evidencePath $evidence $recoveryAction $archiveReady
    $script:ManualRoots=$null; $script:ManualSignature=$null; $script:DiscoverySignature=$null
    $roots=@(& $Discover); $confirmedDiscoverySignature=$script:DiscoverySignature; $root=Choose-Root $roots $Mode
    if ($IsolatedProbe -and !([IO.Path]::GetFullPath($root).StartsWith($probeRoot+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase))) {throw 'Probe destination must remain in private temporary root'}
    $confirmedTarget=Join-Path $root $Identity; Assert-PlainPath $confirmedTarget
    $confirmedJournal=Join-Path $root '.tectra-roofstudio-deployment/active.json'; Assert-PlainPath $confirmedJournal
    $confirmedTargetPresent=Test-Path -LiteralPath $confirmedTarget; $confirmedDigest=$null; $confirmedJournalDigest=$null
    if ($Mode -eq 'recover') {
        $confirmedRecord=Read-Journal $confirmedJournal; $confirmedJournalDigest=(Get-FileHash -LiteralPath $confirmedJournal -Algorithm SHA256).Hash
        if ($confirmedRecord.state -eq 'verified') {$expectedRecoveryDigest=$confirmedRecord.new_digest}
        elseif ($confirmedRecord.has_old) {$expectedRecoveryDigest=$confirmedRecord.old_digest}
        else {$expectedAbsent=$true}
        $evidence.recovery_expected=if ($expectedAbsent) {'absence'} else {'verified identity'}
    }
    elseif ($confirmedTargetPresent) {$null=Test-OwnedTree $confirmedTarget; $confirmedDigest=Marker-Digest $confirmedTarget}
    Write-Host ('Destination: '+(Join-Path $root $Identity))
    Write-Host 'Keep Revit and the project open; close only any active TECTRA window before confirming.'
    if ((& $Confirm) -cne 'CONFIRM') {throw 'Destination not confirmed'}
    $script:DiscoverySignature=$null
    $normalized=@(Normalize-Roots @(& $Discover)); if ($confirmedDiscoverySignature -cne $script:DiscoverySignature) {throw 'Discovery source changed during confirmation'}; if ($normalized.Count -ne $roots.Count -or @($roots | Where-Object {$_ -notin $normalized}).Count -or $root -notin $normalized) {throw 'Registered roots changed during confirmation'}
    $existing=@($normalized | Where-Object {Test-Path -LiteralPath (Join-Path $_ $Identity)})
    $pending=@($normalized | Where-Object {Test-Path -LiteralPath (Join-Path $_ '.tectra-roofstudio-deployment/active.json')})
    if ($existing.Count -gt 1 -or $pending.Count -gt 1 -or ($existing.Count -eq 1 -and $existing[0] -ne $root) -or ($pending.Count -eq 1 -and ($Mode -ne 'recover' -or $pending[0] -ne $root))) {throw 'Deployment destination state changed during confirmation'}
    Assert-PlainPath $confirmedTarget; Assert-PlainPath $confirmedJournal
    if ((Test-Path -LiteralPath $confirmedTarget) -ne $confirmedTargetPresent) {throw 'Deployment destination state changed during confirmation'}
    if ($Mode -eq 'recover') {$null=Read-Journal $confirmedJournal; if ((Get-FileHash -LiteralPath $confirmedJournal -Algorithm SHA256).Hash -cne $confirmedJournalDigest) {throw 'Recovery journal changed during confirmation'}}
    elseif ($confirmedTargetPresent) {$null=Test-OwnedTree $confirmedTarget; if ((Marker-Digest $confirmedTarget) -cne $confirmedDigest) {throw 'Deployment destination changed during confirmation'}}
    $evidence.discovery='confirmed'; $evidence.stage='revalidate'; Write-WorkflowEvidence $evidencePath $evidence $recoveryAction $archiveReady
    # Revalidate the exact source after interactive discovery and before touching live files.
    if ($Mode -in 'install','update') {
        $null=Test-PackageIntegrity $Package
        if (!$IsolatedProbe) {Assert-LiveReleaseReadiness $Package}
        if ((Marker-Digest $Source) -cne $sourceDigest) {throw 'Source changed after preflight'}
    }
    $evidence.installation='started'; $evidence.stage='deployment'; Write-WorkflowEvidence $evidencePath $evidence $recoveryAction $archiveReady
    $target=Join-Path $root $Identity
    if (Test-Path -LiteralPath $target) {try {$beforeDigest=Marker-Digest $target} catch {}}
    $liveAttempted=$true
    $result=Invoke-Deployment $root $Mode $Source
    $deploymentReturned=$true
    $target=Join-Path $root $Identity
    if (Test-Path -LiteralPath $target) {
        $actual=Test-OwnedTree $target
        $evidence.installed_version=[string]$actual.version
        $evidence.installed_marker_sha256=Marker-Digest $target
    }
    if ($Mode -eq 'recover') {
        if ($expectedAbsent -and (Test-Path -LiteralPath $target)) {throw 'Fresh recovery did not verify expected absence'}
        if (!$expectedAbsent -and (!$evidence.installed_marker_sha256 -or $evidence.installed_marker_sha256 -cne $expectedRecoveryDigest)) {throw 'Recovery final identity mismatch'}
        $evidence.recovery_verified=$evidence.recovery_expected
    } elseif (!(Test-Path -LiteralPath $target)) {throw 'Final target missing'}
    $verifiedDeployment=$true
    $evidence.installation='verified'; $evidence.stage='completed'; $evidence.status=if ($Mode -eq 'recover') {'recovered'} elseif ($Mode -eq 'rollback') {'rolled back'} else {'installed'}
    try {
        if (!$archiveReady -or $evidence.reporting -eq 'degraded') {throw 'Primary reporting unavailable'}
        Save-PreflightEvidence $evidencePath $evidence -Compact
        Assert-PlainPath $log
        Add-Content -LiteralPath $log -Value "$(Get-Date -Format o) $Mode completed"
    } catch {
        $evidence.reporting='degraded'; $evidence.installation='verified/reporting degraded'
        Write-Warning 'Deployment verified; reporting degraded. Preserve local evidence.'
        if ($archiveReady) {try {Save-PreflightEvidence $evidencePath $evidence -Compact} catch {Write-Warning 'Compatibility report unavailable'}}
        try {$report=[pscustomobject]@{schema=1;product=$Product;operation_id=$evidence.run_id;version=$evidence.version;timestamp_utc=[DateTime]::UtcNow.ToString('o');mode=$Mode;status=$evidence.status;verified_deployment=$true;installation=$evidence.installation;recovery_expected=$evidence.recovery_expected;recovery_verified=$evidence.recovery_verified;installed_version=$evidence.installed_version;installed_marker_sha256=$evidence.installed_marker_sha256;failure=(Get-FailureDetail $_)}; $fallback=Save-FailureFallback $local $report; Write-Host ('SEND THIS REPORT TO MANAGEMENT: '+$fallback)} catch {Write-Warning 'Degraded report unavailable'}
    }
    Write-Host $result
    Write-Host ('Current compatibility report: '+$evidencePath)
    if ($recoveryAction) {Write-Host 'Recovery or rollback verified. Keep Revit and the project open.'} else {Write-Host 'Installation verified. Keep Revit and the project open; Reload pyRevit only after management authorizes this release.'}
    return 0
 } catch {
    $originalRecord=$_
    # Capture original error before any nested catches/report failures.
    Write-Host ('Deployment stopped: '+$originalRecord.Exception.Message) -ForegroundColor Red
    try {$detail=Get-FailureDetail $originalRecord} catch {$detail=[pscustomobject]@{exception_type='Unavailable';reason='Original error displayed in console; detail extraction failed'}}
    $stage='environment'; $op=[Guid]::NewGuid().ToString('N'); $cases=@(); $preflightCompleted=$false
    if ($evidence) {$stage=$evidence.stage; $op=$evidence.run_id; $cases=@($evidence.fixture_results); $preflightCompleted=(!$recoveryAction -and $cases.Count -eq $MandatoryCases.Count -and @($cases | Where-Object status -ne 'PASS').Count -eq 0 -and $evidence.workflow_probe -eq 'PASS' -and $evidence.native_regression -eq 'PASS')}
    $recovery='not applicable'; $previous='unknown'; $modified='not attempted'
    if ($liveAttempted) {
        $modified='unknown'; $recovery='unknown'
        try {
            $journal=Join-Path $root '.tectra-roofstudio-deployment/active.json'; Assert-PlainPath $journal
            $recovery=if (Test-Path -LiteralPath $journal) {'required'} else {'no active journal'}
            if ($beforeDigest -and (Test-Path -LiteralPath (Join-Path $root $Identity))) {
                $current=Marker-Digest (Join-Path $root $Identity)
                $previous=if ($beforeDigest -ceq $current) {'prior live marker matches; integrity not established'} else {'prior live marker differs; backups retained'}
            } elseif (!$beforeDigest) {$previous='no prior verified marker observed'}
        } catch {}
    }
    $recoveryOutcome=[string]$originalRecord.Exception.Data['tectra_recovery']; if (!$recoveryOutcome) {$recoveryOutcome='not recorded'}
    $failure=[pscustomobject]@{schema=1;product=$Product;version='0.2.6';mode=$Mode;operation_id=$op;stage=$stage;timestamp_utc=[DateTime]::UtcNow.ToString('o');powershell=$PSVersionTable.PSVersion.ToString();dotnet=[Environment]::Version.ToString();failure=$detail;preflight_completed=$preflightCompleted;live_deployment_attempted=$liveAttempted;installation_files_modified=$modified;verified_deployment=$verifiedDeployment;recovery_required=$recovery;previous_installation=$previous;recovery_outcome=$recoveryOutcome;payload=if ($evidence) {$evidence.payload} else {'not checked'};discovery=if ($evidence) {$evidence.discovery} else {'not checked'};installation=if ($evidence) {$evidence.installation} else {'not attempted'};fixture_results=$cases;workflow_probe=if ($evidence) {$evidence.workflow_probe} else {'not attempted'};workflow_results=if ($evidence) {@($evidence.workflow_results)} else {@()};fixture_failure=if ($evidence) {$evidence.fixture_failure} else {$null};fixture_exit_code=if ($evidence) {$evidence.fixture_exit_code} else {$null};workflow_exit_code=if ($evidence) {$evidence.workflow_exit_code} else {$null};fixture_process=if ($evidence) {$evidence.fixture_process} else {$null};workflow_process=if ($evidence) {$evidence.workflow_process} else {$null};discovery_processes=if ($evidence) {@($evidence.discovery_processes)} else {@()};workflow_failure=if ($evidence) {$evidence.workflow_failure} else {$null};native_process=if ($evidence) {$evidence.native_process} else {$null};native_regression=if ($evidence) {$evidence.native_regression} else {'not attempted'};native_results=if ($evidence) {@($evidence.native_results)} else {@()};native_failure=if ($evidence) {$evidence.native_failure} else {$null}}
    if ($deploymentReturned -and !$verifiedDeployment) {$failure.installation='final verification failed'}
    elseif ($liveAttempted -and $recovery -eq 'required') {$failure.installation='failed/recovery required'}
    elseif ($liveAttempted -and $recoveryOutcome -ne 'not recorded' -and $recoveryOutcome -ne 'blocked') {$failure.installation='failed/recovered'}
    elseif ($liveAttempted) {$failure.installation='failed; no recovery confirmation'}
    # Original error already displayed before any secondary diagnostics.
    Write-Host 'Do not reload after a failed deployment. Keep Revit and your project open. Send the local report to management.'
    if ($lock -and $archiveReady -and $evidence -and $evidencePath) {
        $evidence.status='blocked'; if ($evidence.installation -eq 'started') {$evidence.installation=$failure.installation}
        $evidence | Add-Member -NotePropertyName failure -NotePropertyValue $detail -Force
        try {Save-PreflightEvidence $evidencePath $evidence -Compact; Write-Host 'Current compatibility status saved.'} catch {Write-Warning 'Compatibility report could not be saved.'}
    }
    try {$fallback=Save-FailureFallback $local $failure; Write-Host ('SEND THIS REPORT TO MANAGEMENT: '+$fallback)} catch {Write-Warning 'No failure report could be written. The original error is displayed above.'}
    if ($lock -and $log) {try {Assert-PlainPath $log; Add-Content -LiteralPath $log -Value "$(Get-Date -Format o) $Mode failed"} catch {}}
    return 1
} finally {$script:ActiveDeploymentEvidence=$null; $script:ManualRoots=$null; $script:ManualSignature=$null; $script:DiscoverySignature=$null; if ($lock) {$lock.Dispose()}}

}
if ($LibraryOnly) {return}
# No test arguments are exposed by the BAT launchers.
exit (Invoke-DeploymentWorkflow $Mode $env:LOCALAPPDATA {Get-RegisteredRoots} {Read-Host 'Type CONFIRM to proceed with this TECTRA destination'})
