$MandatoryCases=@(
    'fresh install with spaces and Unicode',
    'unrelated extension protected',
    'registered custom config without CLI',
    'CLI env parsing',
    'multiple roots prefer existing owned installation',
    'duplicates rejected',
    'missing and stale roots',
    'corrupt source rejected',
    'corrupt inventory rejected',
    'unexpected source file rejected',
    'update removes obsolete inventory and preserves preferences',
    'failed final verification restores prior version and retains backup',
    'same version failed final verification restores backup',
    'fresh failed final verification leaves no corrupt active extension',
    'interrupted move recovered by dedicated command',
    'rollback retains previous backup',
    'tampered marker blocks unsafe quarantine',
    'invalid deployment action refused',
    'preflight accepts complete current fixture evidence',
    'preflight rejects skipped or failed mandatory fixture',
    'preflight rejects incomplete duplicate or stale fixture evidence',
    'preflight rejects corrupt or incomplete package inventory',
    'locked source prevents replacement',
    'directory junction refused',
    'atomic report creation repeated updates and prior evidence',
    'atomic report invalid destination and interrupted write',
    'locked report preserves prior and independent fallback',
    'journal repeated atomic write retains prior state',
    'config accepts empty JSON array',
    'config accepts multiple escaped Unicode roots and duplicates',
    'config rejects non-string JSON elements',
    'config rejects malformed or injected JSON',
    'config rejects ambiguous or invalid sections and roots',
    'config fallback requires confirmation and available roots',
    'config failure detail preserves safe internal reason',
    'managed evidence archives prior operation and compacts stages'
)
# Dot-sourced by Deploy.ps1; no writes to registered roots during preflight.
# ProcessRunner.cs replaces WaitForExit(...) with bounded native handle waits and job accounting; exit is captured before disposal.
function Test-PackageIntegrity([string]$Root) {
    Assert-PlainPath $Root
    $manifest=Join-Path $Root 'releases/FILE_MANIFEST.sha256'; Assert-PlainPath $manifest
    $expected=@{}
    foreach ($line in Get-Content -LiteralPath $manifest -Encoding UTF8) {
        if ($line -notmatch '^([a-f0-9]{64})  (.+)$') {throw 'Invalid release inventory'}
        $digest=$Matches[1]; $rel=$Matches[2]
        if ($rel -notmatch '^[^/\\:]+(/[^/\\:]+)*$' -or ($rel.Split('/') | Where-Object {$_ -in '.', '..' -or $_ -match '[. ]$|[<>"|?*]|^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)'})) {throw 'Unsafe release inventory path'}
        if ($expected.ContainsKey($rel) -or $rel -eq 'releases/FILE_MANIFEST.sha256') {throw 'Duplicate release inventory'}
        $expected[$rel]=$digest
        $file=Join-Path $Root ($rel.Replace('/',[IO.Path]::DirectorySeparatorChar)); Assert-PlainPath $file
        if (!(Test-Path -LiteralPath $file -PathType Leaf) -or (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ine $digest) {throw 'Release file checksum mismatch'}
    }
    foreach ($name in @('installer/Deploy.ps1','installer/Preflight.ps1','installer/ProcessRunner.ps1','installer/ProcessRunner.cs','tests/test_deploy.ps1','tests/test_workflow.ps1','tests/test_process_runner.ps1','tests/test_rc04_c02.ps1','releases/RELEASE_MANIFEST.json','TECTRA_RoofStudio.extension/tectra-install.json')) {if (!$expected.ContainsKey($name)) {throw 'Required preflight file not in release inventory'}}
    foreach ($item in Get-PlainFiles $Root) {
        $rel=$item.FullName.Substring($Root.TrimEnd([IO.Path]::DirectorySeparatorChar).Length+1).Replace([IO.Path]::DirectorySeparatorChar,'/')
        if ($rel -ne 'releases/FILE_MANIFEST.sha256' -and !$expected.ContainsKey($rel)) {throw 'Unexpected file in release package; extract a clean copy'}
    }
    $release=Get-Content -LiteralPath (Join-Path $Root 'releases/RELEASE_MANIFEST.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $payload=Test-OwnedTree (Join-Path $Root $Identity)
    if ($release.product -cne 'TECTRA Roof Studio' -or $release.phase -cne '01' -or $release.version -cne $payload.version) {throw 'Release and payload identity mismatch'}
    return $payload
}
function Assert-CompleteFixtures($Result,[string]$RunId) {
    if (($Result.schema -isnot [int] -and $Result.schema -isnot [long]) -or $Result.schema -ne 1 -or $Result.run_id -isnot [string] -or $Result.run_id -cnotmatch '^[a-f0-9]{32}$' -or $Result.run_id -cne $RunId -or $Result.results -isnot [array]) {throw 'Fixture evidence is stale or invalid'}
    if (@($Result.results).Count -ne $MandatoryCases.Count) {throw 'Mandatory installer fixtures did not complete'}
    $seen=@{}
    foreach ($case in @($Result.results)) {
        if ($case.name -cnotin $MandatoryCases -or $seen.ContainsKey($case.name) -or $case.status -cnotin @('PASS','FAIL','SKIP')) {throw 'Unexpected or duplicate fixture result'}
        $seen[$case.name]=$case.status
    }
    if ($seen.Count -ne $MandatoryCases.Count) {throw 'Mandatory installer fixtures did not complete'}
    if (@($seen.Values | Where-Object {$_ -cne 'PASS'}).Count) {throw 'Mandatory installer fixture failed or was skipped'}
}
function Invoke-Preflight($Evidence,[string]$EvidencePath,[bool]$IsolatedProbe=$false,[switch]$Compact) {
    if ($env:OS -ne 'Windows_NT' -or $PSVersionTable.PSVersion -lt [version]'5.1') {throw 'Windows PowerShell 5.1 or later required'}
    $Evidence.stage='payload'; Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
    try {$meta=Test-PackageIntegrity $Package; if ($meta.version -cne $Evidence.version) {throw 'Preflight version mismatch'}; $Evidence.payload='verified'} catch {$Evidence.payload='failed'; throw}
    Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
    $Evidence.stage='fixtures'; Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
    $digest=Marker-Digest $Source
    $tempBase=[IO.Path]::GetTempPath(); Assert-PlainPath $tempBase
    $temp=Join-Path $tempBase ('tectra-preflight-'+$Evidence.run_id)
    if (Test-Path -LiteralPath $temp) {throw 'Preflight temporary path already exists'}
    [IO.Directory]::CreateDirectory($temp) | Out-Null; Assert-PlainPath $temp
    $resultPath=Join-Path $temp 'result.json'; $stdout=Join-Path $temp 'stdout.txt'; $stderr=Join-Path $temp 'stderr.txt'
    $workflowResult=Join-Path $temp 'workflow.json'; $workflowOut=Join-Path $temp 'workflow-stdout.txt'; $workflowErr=Join-Path $temp 'workflow-stderr.txt'
    $proc=$null; $allChildrenClosed=$true; $nativeResult=Join-Path $temp 'native.json'
    try {
        $engine=Join-Path $PSHOME 'powershell.exe'; if (!(Test-Path -LiteralPath $engine -PathType Leaf)) {$engine=Join-Path $PSHOME 'pwsh.exe'}; if (!(Test-Path -LiteralPath $engine -PathType Leaf)) {throw 'Windows PowerShell executable unavailable'}
        $script=Join-Path $Package 'tests/test_deploy.ps1'; Assert-PlainPath $script
        Write-Host 'Checking installation safety in private temporary folders. No live extensions are being modified.'
        $proc=Invoke-OwnedChild $engine @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$script,'-ResultPath',$resultPath,'-RunId',$Evidence.run_id) 300000
        $allChildrenClosed=(!$proc.Started -or ($proc.TerminationConfirmed -and $proc.Drained)); $Evidence.fixture_process=New-ChildEvidence $proc; $Evidence.fixture_exit_code=$proc.ExitCode
        if (!$proc.TerminationConfirmed -or !$proc.Drained) {Assert-ChildSuccess $proc}
        Assert-PlainPath $resultPath
        if (!(Test-Path -LiteralPath $resultPath -PathType Leaf) -or (Get-Item -LiteralPath $resultPath).Length -gt 262144) {throw 'Missing or invalid fixture result'}
        $result=Get-Content -LiteralPath $resultPath -Raw -Encoding UTF8 | ConvertFrom-Json
        # Preserve only allowlisted, current-run outcomes, never raw fixture output or paths.
        if ($result.schema -eq 1 -and $result.run_id -ceq $Evidence.run_id) {
            $Evidence.fixture_results=@($result.results | Select-Object -First 37 | ForEach-Object {Convert-SafeCase $_ $MandatoryCases})
            Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
        }
        Assert-CompleteFixtures $result $Evidence.run_id
        Assert-ChildSuccess $proc; $Evidence.fixture_process.validation='PASS'
        if ((Marker-Digest $Source) -cne $digest) {throw 'Source changed during preflight'}
        Write-Host ('Safety checks passed: '+$MandatoryCases.Count+' mandatory installer fixtures.')
        $Evidence.stage='native'; $Evidence.native_regression='started'; Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
        $nativeScript=Join-Path $Package 'tests/test_rc04_c02.ps1'; Assert-PlainPath $nativeScript
        $proc=Invoke-OwnedChild $engine @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$nativeScript,'-ResultPath',$nativeResult,'-RunId',$Evidence.run_id) 240000
        $allChildrenClosed=$allChildrenClosed -and (!$proc.Started -or ($proc.TerminationConfirmed -and $proc.Drained))
        $Evidence.native_process=New-ChildEvidence $proc
        if (!$proc.TerminationConfirmed -or !$proc.Drained) {Assert-ChildSuccess $proc}
        Assert-PlainPath $nativeResult
        if (!(Test-Path -LiteralPath $nativeResult -PathType Leaf) -or (Get-Item -LiteralPath $nativeResult).Length -gt 65536) {throw 'Missing native regression evidence'}
        $native=Get-Content -LiteralPath $nativeResult -Raw -Encoding UTF8 | ConvertFrom-Json
        $nativeNames=@('owned process runner','checkpoint release readiness','recovery with locked report','destination change refusal','nested evidence sanitization','verified journal retention')
        if (($native.schema -isnot [int] -and $native.schema -isnot [long]) -or $native.schema -ne 1 -or $native.run_id -isnot [string] -or $native.run_id -cne $Evidence.run_id -or $native.results -isnot [array] -or @($native.results).Count -ne $nativeNames.Count) {throw 'Invalid native regression evidence'}
        $Evidence.native_results=@($native.results | ForEach-Object {Convert-SafeCase $_ $nativeNames})
        if (@($Evidence.native_results | Select-Object -ExpandProperty name -Unique).Count -ne $nativeNames.Count -or @($Evidence.native_results | Where-Object status -cne 'PASS').Count) {throw 'Mandatory native regression failed or incomplete'}
        Assert-ChildSuccess $proc
        $Evidence.native_process.validation='PASS'; $Evidence.native_regression='PASS'; Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
        if ($IsolatedProbe) {$Evidence.workflow_probe='isolated probe only'} else {
            # Run the actual complete workflow in a child with private destinations.
            # That child still runs all mandatory helper fixtures, but does not
            # recursively invoke this integration probe. Production cannot skip it.
            $proc=$null
            $Evidence.stage='workflow'; $Evidence.workflow_probe='started'; Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
            $workflowScript=Join-Path $Package 'tests/test_workflow.ps1'; Assert-PlainPath $workflowScript
            Write-Host 'Checking the complete installation workflow in an isolated test directory.'
            $proc=Invoke-OwnedChild $engine @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$workflowScript,'-ResultPath',$workflowResult,'-RunId',$Evidence.run_id) 1500000
            $allChildrenClosed=$allChildrenClosed -and (!$proc.Started -or ($proc.TerminationConfirmed -and $proc.Drained)); $Evidence.workflow_process=New-ChildEvidence $proc; $Evidence.workflow_exit_code=$proc.ExitCode
            if (!$proc.TerminationConfirmed -or !$proc.Drained) {Assert-ChildSuccess $proc}
            Assert-PlainPath $workflowResult
            if (!(Test-Path -LiteralPath $workflowResult -PathType Leaf) -or (Get-Item -LiteralPath $workflowResult).Length -gt 262144) {throw 'Full workflow probe evidence missing'}
            $w=Get-Content -LiteralPath $workflowResult -Raw -Encoding UTF8 | ConvertFrom-Json
            $names=@('actual isolated full workflow','actual repeated workflow blocked by locked report','actual repeated full preflight discovery failure')
            if (($w.schema -isnot [int] -and $w.schema -isnot [long]) -or $w.schema -ne 1 -or $w.run_id -isnot [string] -or $w.run_id -cne $Evidence.run_id -or $w.results -isnot [array]) {throw 'Invalid full workflow evidence'}
            $Evidence.workflow_results=@($w.results | Select-Object -First 4 | ForEach-Object {Convert-SafeCase $_ $names -Workflow})
            Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
            Assert-ChildSuccess $proc
            if (@($w.results).Count -ne $names.Count -or @($Evidence.workflow_results | Select-Object -ExpandProperty name -Unique).Count -ne $names.Count -or @($Evidence.workflow_results | Where-Object status -cne 'PASS').Count -ne 0) {throw 'Mandatory full workflow safety probe failed or incomplete'}
            $Evidence.workflow_process.validation='PASS'; $Evidence.workflow_probe='PASS'; Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact
        }

    } catch {
        $originalRecord=$_
        if ($Evidence.stage -eq 'native') {$Evidence.native_regression='FAIL'; if ($Evidence.native_process) {$Evidence.native_process.validation='FAIL'}; $Evidence | Add-Member -NotePropertyName native_failure -NotePropertyValue (Get-FailureDetail $originalRecord) -Force}
        elseif ($Evidence.stage -eq 'workflow') {
            $Evidence.workflow_probe='FAIL'; $Evidence.workflow_failure=Get-FailureDetail $originalRecord
            if ($Evidence.workflow_process -and $Evidence.workflow_process.validation -ne 'PASS') {$Evidence.workflow_process.validation='FAIL'}
        } else {
            $Evidence.fixture_failure=Get-FailureDetail $originalRecord
            if ($Evidence.fixture_process -and $Evidence.fixture_process.validation -ne 'PASS') {$Evidence.fixture_process.validation='FAIL'}
        }
        # Preserve evidence independently before temporary cleanup, even if primary save fails.
        try {Save-PreflightEvidence $EvidencePath $Evidence -Compact:$Compact} catch {Write-Warning 'Intermediate fixture failure evidence could not be saved; final independent fallback will preserve it'}
        throw $originalRecord
    } finally {
        # Only the three known files in our newly created temporary directory are removed.
        # Preserve unknown contents or unsafe paths instead of following them.
        try {
            if (!$allChildrenClosed -or ($proc -and $proc.Started -and (!$proc.TerminationConfirmed -or !$proc.Drained))) {throw 'Child or inherited streams not confirmed closed'}
            Assert-PlainPath $temp
            foreach ($file in @($resultPath,$stdout,$stderr,$workflowResult,$workflowOut,$workflowErr,$nativeResult)) {Assert-PlainPath $file; if (Test-Path -LiteralPath $file -PathType Leaf) {Remove-Item -LiteralPath $file}}
            [IO.Directory]::Delete($temp,$false)
        } catch {Write-Warning 'Preflight temporary evidence retained; cleanup refused.'}
    }
    return $digest
}
