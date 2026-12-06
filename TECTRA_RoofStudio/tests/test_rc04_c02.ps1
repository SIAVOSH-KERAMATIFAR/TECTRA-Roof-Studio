# Additional mandatory native gate. Never calls install/update preflight recursively.
param([string]$ResultPath='', [string]$RunId='')
$ErrorActionPreference='Stop'
. (Join-Path (Split-Path -Parent $PSScriptRoot) 'installer/Deploy.ps1') -LibraryOnly
$root=Join-Path ([IO.Path]::GetTempPath()) ('tectra-workflow-'+[Guid]::NewGuid().ToString('N'))
Assert-PlainPath $root
if (Test-Path -LiteralPath $root) {throw 'Native fixture root already exists'}
[IO.Directory]::CreateDirectory($root)|Out-Null
$script:results=@(); $script:failed=$false
function Check($condition,[string]$message) {if (!$condition) {throw $message}}
function Native-Case([string]$Name,[scriptblock]$Body) {
    try {& $Body; $script:results+=@([pscustomobject]@{name=$Name;status='PASS'}); Write-Host ('PASS '+$Name)}
    catch {$script:failed=$true; $script:results+=@([pscustomobject]@{name=$Name;status='FAIL';failure=(Get-FailureDetail $_)}); Write-Host ('FAIL '+$Name)}
}
function New-RecoveryCase([string]$Name,[bool]$HasOld) {
    $dest=Join-Path $root $Name; [IO.Directory]::CreateDirectory($dest)|Out-Null
    $work=Join-Path $dest '.tectra-roofstudio-deployment'; [IO.Directory]::CreateDirectory($work)|Out-Null
    $id=[Guid]::NewGuid().ToString('N'); $target=Join-Path $dest $Identity
    $digest=Marker-Digest $Source; $oldDigest=$null
    if ($HasOld) {
        $old=Join-Path $work ('backup-'+$id); $null=Copy-VerifiedTree $Source $old
        $marker=Join-Path $old 'tectra-install.json'; $meta=Get-Content -LiteralPath $marker -Raw -Encoding UTF8|ConvertFrom-Json
        $meta.version='1.0.0'; $meta|ConvertTo-Json -Depth 6|Set-Content -LiteralPath $marker -Encoding UTF8
        $oldDigest=Marker-Digest $old
    }
    $null=Copy-VerifiedTree $Source $target
    $journal=Join-Path $work 'active.json'; $record=[pscustomobject]@{schema=1;product=$Product;id=$id;new_digest=$digest;old_digest=$oldDigest;has_old=$HasOld;state='live_moved'}
    Write-Journal $journal $record 'live_moved'
    return [pscustomobject]@{dest=$dest;journal=$journal;target=$target;old_digest=$oldDigest}
}
try {
    Native-Case 'owned process runner' {
        # Invoke in the same process, retaining the containment failure flag.
        & (Join-Path $PSScriptRoot 'test_process_runner.ps1')
    }
    Native-Case 'checkpoint release readiness' {
        $blocked=$false; try {Assert-LiveReleaseReadiness $Package} catch {$blocked=$true}
        # This archive is a development checkpoint. Future controlled releases exercise
        # the same guard against a synthetic incomplete manifest below, not the live candidate.
        $fake=Join-Path $root 'guard'; [IO.Directory]::CreateDirectory((Join-Path $fake 'releases'))|Out-Null; [IO.Directory]::CreateDirectory((Join-Path $fake 'project'))|Out-Null
        $release=[pscustomobject]@{product='TECTRA Roof Studio';phase='01';version='1.0.0';status='development_incomplete';installation_authorized=$false;assignment_id='test'}
        $assignment=[pscustomobject]@{release_version='1.0.0';id='test';conditions=[pscustomobject]@{no_installation=$true}}
        $rp=Join-Path $fake 'releases/RELEASE_MANIFEST.json'; $ap=Join-Path $fake 'project/CURRENT_ASSIGNMENT.json'
        Write-AtomicText $rp ($release|ConvertTo-Json); Write-AtomicText $ap ($assignment|ConvertTo-Json -Depth 4)
        $refused=$false; try {Assert-LiveReleaseReadiness $fake} catch {$refused=$true}; Check $refused 'Incomplete package passed readiness guard'
        $release.status='release_candidate'; $release.installation_authorized=$true; $assignment.conditions.no_installation=$false
        Write-AtomicText $rp ($release|ConvertTo-Json); Write-AtomicText $ap ($assignment|ConvertTo-Json -Depth 4)
        $refused=$false; try {Assert-LiveReleaseReadiness $fake} catch {$refused=$true}; Check $refused 'Candidate without independent authorization passed'
        $decision=[pscustomobject]@{id='test';authority='independent_management';phase='01';release_version='1.0.0';decision='review';installation_authorized=$true;conditions=[pscustomobject]@{no_installation=$false}}
        Write-AtomicText (Join-Path $fake 'project/MANAGEMENT_DECISIONS.json') (ConvertTo-Json -InputObject @($decision) -Depth 5)
        Assert-LiveReleaseReadiness $fake
        $actual=Get-Content -LiteralPath (Join-Path $Package 'releases/RELEASE_MANIFEST.json') -Raw|ConvertFrom-Json
        if ($actual.status -eq 'development_incomplete') {Check $blocked 'Actual checkpoint was not blocked'}
    }
    Native-Case 'recovery with locked report' {
        foreach ($hasOld in @($false,$true)) {
            $case=New-RecoveryCase ('recovery-'+$hasOld) $hasOld
            $localBase=Join-Path $root ('local-'+$hasOld); $folder=Join-Path $localBase 'TECTRA/RoofStudio'; [IO.Directory]::CreateDirectory($folder)|Out-Null
            $report=Join-Path $folder 'compatibility.json'; Write-AtomicText $report 'unrelated previous report'
            $locked=[IO.File]::Open($report,'Open','ReadWrite','None')
            try {$rc=Invoke-DeploymentWorkflow recover $localBase {$case.dest} {'CONFIRM'} $true; Check ($rc -eq 0) 'Recovery incorrectly blocked by report'} finally {$locked.Dispose()}
            Check (!(Test-Path -LiteralPath $case.journal)) 'Recovery journal not finalized'
            if ($hasOld) {$null=Test-OwnedTree $case.target; Check ((Marker-Digest $case.target) -ceq $case.old_digest) 'Restored old identity mismatch'}
            else {Check (!(Test-Path -LiteralPath $case.target)) 'Expected absence not verified'}
            Check ([IO.File]::ReadAllText($report) -ceq 'unrelated previous report') 'Locked report was overwritten'
            $fallback=@(Get-ChildItem -LiteralPath $folder -Filter 'TECTRA-install-failure-*.json' -File)
            Check ($fallback.Count -eq 1) 'Independent degraded report missing'
            $f=Get-Content -LiteralPath $fallback[0].FullName -Raw|ConvertFrom-Json
            Check ($f.verified_deployment -eq $true -and $f.status -eq 'recovered' -and $f.recovery_verified -eq $f.recovery_expected) 'Verified recovery outcome missing'
        }
    }
    Native-Case 'destination change refusal' {
        $case=New-RecoveryCase 'changed-destination' $false; $localBase=Join-Path $root 'changed-local'
        $other=Join-Path $root 'other'; [IO.Directory]::CreateDirectory($other)|Out-Null
        $script:changed=$false
        $rc=Invoke-DeploymentWorkflow recover $localBase {if ($script:changed) {$other} else {$case.dest}} {$script:changed=$true; 'CONFIRM'} $true
        Check ($rc -eq 1 -and (Test-Path -LiteralPath $case.journal) -and (Test-Path -LiteralPath $case.target)) 'Destination change did not stop recovery'
    }
    Native-Case 'nested evidence sanitization' {
        $f=[pscustomobject]@{error_id='CONFIG_ROOT_VALUE';reason='secret path C:/secret';exception_type='System.ArgumentException';arbitrary='credential';line=12}
        $ctx=[pscustomobject]@{operation_id=('a'*32);stage='discovery';failure=$f;fixture_failure=$f;failed_fixtures=@([pscustomobject]@{name=$MandatoryCases[0];status='FAIL';failure=$f});raw='credential'}
        $item=[pscustomobject]@{name='probe';status='FAIL';failure=$f;probe_context=$ctx;raw='credential'}
        $safe=Convert-SafeCase $item @('probe') -Workflow; $json=$safe|ConvertTo-Json -Depth 10
        Check ($json -notmatch 'secret|credential|arbitrary' -and $safe.probe_context.failure.reason -ceq 'Invalid userextensions value') 'Nested evidence leaked or lost safe reason'
    }
    Native-Case 'verified journal retention' {
        $folder=Join-Path $root 'journal-retention'; [IO.Directory]::CreateDirectory($folder)|Out-Null
        $j=Join-Path $folder 'active.json'; $id=[Guid]::NewGuid().ToString('N')
        $r=[pscustomobject]@{schema=1;product=$Product;id=$id;new_digest=('a'*64);old_digest=$null;has_old=$false;state='copy_pending'}
        foreach ($state in @('copy_pending','staged','replace_pending','live_moved','verified')) {Write-Journal $j $r $state}
        $unknown=$j+'.previous-'+[Guid]::NewGuid().ToString('N'); Write-AtomicText $unknown 'unknown user file'
        $other=$j+'.previous-'+[Guid]::NewGuid().ToString('N'); $prior=[pscustomobject]@{schema=1;product=$Product;id=([Guid]::NewGuid().ToString('N'));new_digest=('b'*64);old_digest=$null;has_old=$false;state='copy_pending'}
        Write-AtomicText $other ($prior|ConvertTo-Json)
        Complete-VerifiedJournal $j $r
        Check (!(Test-Path -LiteralPath $j)) 'Verified journal not retired'
        Check ((Test-Path -LiteralPath $unknown) -and (Test-Path -LiteralPath $other)) 'Unknown or incident evidence pruned'
        $remaining=@(Get-ChildItem -LiteralPath $folder -Filter 'active.json.previous-*' -File|Where-Object {$_.FullName -notin @($unknown,$other)})
        Check ($remaining.Count -eq 2) 'Same-operation journal snapshots not bounded'
    }
} finally {
    # A failed containment proof may leave a child using a private tree. Preserve it.
    if (!$script:UnsafeOwnedChild) {Assert-PlainPath $root; $null=@(Get-PlainFiles $root); Remove-Item -LiteralPath $root -Recurse -Force}
    else {$script:failed=$true; Write-Warning 'Private native fixture tree retained: child closure not confirmed'}
}
if ($ResultPath) {
    if ($RunId -cnotmatch '^[a-f0-9]{32}$') {throw 'Invalid native regression nonce'}
    Assert-PlainPath $ResultPath; if (Test-Path -LiteralPath $ResultPath) {throw 'Native result already exists'}
    Write-AtomicText $ResultPath ([pscustomobject]@{schema=1;run_id=$RunId;results=$script:results}|ConvertTo-Json -Depth 8)
}
if ($script:failed) {exit 1}
Write-Host 'PASS RC04 C02 mandatory native regression'
