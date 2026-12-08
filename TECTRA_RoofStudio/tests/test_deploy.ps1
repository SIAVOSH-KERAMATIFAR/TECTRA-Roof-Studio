# Actual Deploy.ps1 functions, using only private temporary fixture trees.
# Run: powershell.exe -NoProfile -ExecutionPolicy Bypass -File tests\test_deploy.ps1
param([string]$ResultPath='', [string]$RunId='')
$ErrorActionPreference='Stop'
. (Join-Path (Split-Path -Parent $PSScriptRoot) 'installer/Deploy.ps1') -LibraryOnly
. (Join-Path $Package 'installer/Preflight.ps1')
$realSource=$Source
$testRoot=Join-Path ([IO.Path]::GetTempPath()) ('tectra-test-'+[Guid]::NewGuid().ToString('N'))
Assert-PlainPath ([IO.Path]::GetTempPath())
if (Test-Path -LiteralPath $testRoot) {throw 'Fixture root unexpectedly exists'}
New-Item -ItemType Directory -Path $testRoot | Out-Null
Assert-PlainPath $testRoot
$script:results=@()
$script:passed=0; $script:failed=0; $script:skipped=0
function Assert-True($Value,[string]$Message) {if (!$Value) {throw $Message}}
function Expect-Error([scriptblock]$Action) {$caught=$false; try {& $Action | Out-Null} catch {$caught=$true}; if (!$caught) {throw 'Expected failure was not raised'}}
function New-Root([string]$Name='root') {$path=Join-Path $case $Name; New-Item -ItemType Directory -Path $path | Out-Null; return $path}
function New-Payload([string]$Name,[string]$Version) {
    $path=Join-Path $case $Name; $null=Copy-VerifiedTree $realSource $path
    $marker=Join-Path $path 'tectra-install.json'; $meta=Get-Content -LiteralPath $marker -Raw -Encoding UTF8 | ConvertFrom-Json
    $meta.version=$Version; $meta | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $marker -Encoding UTF8
    return $path
}
function Installed-Version($Root) {return (Test-OwnedTree (Join-Path $Root $Identity)).version}
function Run-Case([string]$Name,[scriptblock]$Body) {
    $case=Join-Path $testRoot ([Guid]::NewGuid().ToString('N')); New-Item -ItemType Directory -Path $case | Out-Null
    try {& $Body; $script:passed++; $script:results+=@([pscustomobject]@{name=$Name;status='PASS'}); Write-Host "PASS $Name"} catch {$script:failed++; $script:results+=@([pscustomobject]@{name=$Name;status='FAIL';failure=(Get-FailureDetail $_)}); Write-Host "FAIL $Name"}
}
try {
    Run-Case 'fresh install with spaces and Unicode' {
        $root=New-Root ('custom root '+[char]0x00E7); $null=Invoke-Deployment $root install $realSource
        Assert-True ((Installed-Version $root) -eq (Test-OwnedTree $realSource).version) 'Wrong installed version'
    }
    Run-Case 'unrelated extension protected' {
        $root=New-Root; $foreign=Join-Path $root $Identity; New-Item -ItemType Directory -Path $foreign | Out-Null
        Set-Content -LiteralPath (Join-Path $foreign 'private.txt') -Value 'unrelated'
        Expect-Error {Invoke-Deployment $root install $realSource}
        Assert-True ((Get-Content -LiteralPath (Join-Path $foreign 'private.txt')) -eq 'unrelated') 'Unrelated file changed'
    }
    Run-Case 'registered custom config without CLI' {
        $root=New-Root 'custom'; $default=New-Root 'default'; $config=Join-Path $case 'pyRevit_config.ini'
        $value=ConvertTo-Json -InputObject @($root) -Compress
        Set-Content -LiteralPath $config -Value @('[core]',('userextensions = '+$value)) -Encoding UTF8
        $roots=@(Normalize-Roots (Read-ConfigRoots $config $default)); Assert-True ($roots.Count -eq 2 -and $root -in $roots) 'Custom root absent'
    }
    Run-Case 'config accepts empty JSON array' {
        $default=New-Root 'default'; $config=Join-Path $case 'config.ini'
        Set-Content -LiteralPath $config -Value @('[core]','userextensions = []') -Encoding UTF8
        $roots=@(Read-ConfigRoots $config $default); Assert-True ($roots.Count -eq 1 -and $roots[0] -ceq $default) 'Empty array lost default root'
    }
    Run-Case 'config accepts multiple escaped Unicode roots and duplicates' {
        $default=New-Root 'default'; $one=New-Root ('space '+[char]0x00E7); $two=New-Root ('root '+[char]0x06CC); $config=Join-Path $case 'config.ini'
        $json=ConvertTo-Json -InputObject @($one,$two,$one,$default) -Compress
        Set-Content -LiteralPath $config -Value @('[core]',('userextensions = '+$json)) -Encoding UTF8
        $raw=@(Read-ConfigRoots $config $default); Assert-True ($raw.Count -eq 5 -and $raw[1] -ceq $one -and $raw[2] -ceq $two) 'JSON array lost element or order'
        $roots=@(Normalize-Roots $raw); Assert-True ($roots.Count -eq 3 -and $roots[0] -ceq $default -and $roots[1] -ceq $one -and $roots[2] -ceq $two) 'Duplicate roots not normalized'
        Set-Content -LiteralPath $config -Value @('[core]','userextensions = ["C:\\Custom Folder\\Extensions","D:\\Root\\\u00e7"]') -Encoding UTF8
        $raw=@(Read-ConfigRoots $config $default); Assert-True ($raw.Count -eq 3 -and $raw[1] -ceq 'C:\Custom Folder\Extensions' -and $raw[2] -ceq ('D:\Root\'+[char]0x00E7)) 'Escaped Windows paths decoded incorrectly'
    }
    Run-Case 'config rejects non-string JSON elements' {
        $default=New-Root 'default'; $config=Join-Path $case 'config.ini'
        foreach ($json in @('[null]','[true]','[5]','[{}]','[["C:\\nested"]]','["a",null]','["", "b"]','["  "]','["bad\u0000path"]')) {
            Set-Content -LiteralPath $config -Value @('[core]',('userextensions = '+$json)) -Encoding UTF8
            Expect-Error {Read-ConfigRoots $config $default}
        }
    }
    Run-Case 'config rejects malformed or injected JSON' {
        $default=New-Root 'default'; $config=Join-Path $case 'config.ini'
        foreach ($json in @('{"x":1}','["bad",]','["bad"','["bad\q"]','["bad\U0041"]','[],"tectra_roots":["injected"]','["a" "b"]')) {
            Set-Content -LiteralPath $config -Value @('[core]',('userextensions = '+$json)) -Encoding UTF8
            Expect-Error {Read-ConfigRoots $config $default}
        }
    }
    Run-Case 'config rejects ambiguous or invalid sections and roots' {
        $default=New-Root 'default'; $config=Join-Path $case 'config.ini'
        Set-Content -LiteralPath $config -Value @('[core]','userextensions=[]','userextensions=[]') -Encoding UTF8; Expect-Error {Read-ConfigRoots $config $default}
        Set-Content -LiteralPath $config -Value @('[core]','userextensions=[]','userextensions:[]') -Encoding UTF8; Expect-Error {Read-ConfigRoots $config $default}
        Set-Content -LiteralPath $config -Value @('[core]','userextensions=[]','[core]') -Encoding UTF8; Expect-Error {Read-ConfigRoots $config $default}
        Set-Content -LiteralPath $config -Value @('[core]junk','userextensions=[]') -Encoding UTF8; Expect-Error {Read-ConfigRoots $config $default}
        Set-Content -LiteralPath $config -Value @('[other]','userextensions=[]') -Encoding UTF8; Expect-Error {Read-ConfigRoots $config $default}
        Set-Content -LiteralPath $config -Value @('[core]','userextensions=["relative"]') -Encoding UTF8; Expect-Error {Get-ConfirmedConfigRoots $config $default {'CONFIRM'}}
    }
    Run-Case 'config fallback requires confirmation and available roots' {
        $default=New-Root 'default'; $custom=New-Root 'custom'; $config=Join-Path $case 'config.ini'
        $json=ConvertTo-Json -InputObject @($custom) -Compress; Set-Content -LiteralPath $config -Value @('[core]',('userextensions='+$json)) -Encoding UTF8
        $roots=@(Get-ConfirmedConfigRoots $config $default {'CONFIRM'}); Assert-True ($roots.Count -eq 2 -and $custom -in $roots) 'Fallback lost custom root'
        Expect-Error {Get-ConfirmedConfigRoots $config $default {'CANCEL'}}
        Set-Content -LiteralPath $config -Value @('[core]','userextensions=[]') -Encoding UTF8; Expect-Error {Get-ConfirmedConfigRoots $config (Join-Path $case 'missing') {'CONFIRM'}}
    }
    Run-Case 'config failure detail preserves safe internal reason' {
        $default=New-Root 'default'; $config=Join-Path $case 'config.ini'; Set-Content -LiteralPath $config -Value @('[core]','userextensions=[null]') -Encoding UTF8
        $detail=$null; try {Read-ConfigRoots $config $default | Out-Null} catch {$detail=Get-FailureDetail $_}
        Assert-True ($detail.error_id -ceq 'CONFIG_ROOT_VALUE' -and $detail.reason -ceq 'Invalid userextensions value' -and $detail.function -ceq 'Read-ConfigRoots') 'Actionable config failure not retained'
        try {throw ('private secret '+$case)} catch {$unknown=Get-FailureDetail $_}; Assert-True ($unknown.reason -notmatch 'private secret' -and $unknown.error_id -ceq 'INSTALL_UNKNOWN') 'Private exception leaked'
    }
    Run-Case 'managed evidence archives prior operation and compacts stages' {
        $base=New-Root 'evidence'; $folder=Join-Path $base 'TECTRA/RoofStudio'; [IO.Directory]::CreateDirectory($folder) | Out-Null; Expect-Error {Archive-PreviousEvidence $base}; $file=Join-Path $folder 'compatibility.json'; $old=New-PreflightEvidence install; $old.status='blocked'; Save-PreflightEvidence $file $old
        $prior=(Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash; $failure=Save-FailureFallback $folder ([pscustomobject]@{schema=1;product=$Product;operation_id=$old.run_id;failure='prior incident'})
        $unknown=Join-Path $folder 'compatibility.json.unknown.tmp'; Set-Content -LiteralPath $unknown -Value 'unrecognized'
        Archive-PreviousEvidence $folder
        $archive=Join-Path (Join-Path $folder 'evidence-history') $old.run_id
        Assert-True ((Get-FileHash -LiteralPath (Join-Path $archive 'compatibility.json') -Algorithm SHA256).Hash -ceq $prior) 'Previous report not preserved'
        Assert-True (Test-Path -LiteralPath (Join-Path $archive (Split-Path -Leaf $failure))) 'Failure incident not archived'
        Assert-True (!(Test-Path -LiteralPath $failure)) 'Prior failure remains in current report folder'
        $next=New-PreflightEvidence install; Save-PreflightEvidence $file $next -Compact; $next.stage='fixtures'; Save-PreflightEvidence $file $next -Compact
        Assert-True (@(Get-ChildItem -LiteralPath $folder -Filter 'compatibility.json.previous-*').Count -eq 0) 'Redundant stage backups retained'
        Assert-True (Test-Path -LiteralPath $unknown) 'Unknown temp file deleted'
        Assert-True ((Get-Content -LiteralPath $file -Raw | ConvertFrom-Json).run_id -ceq $next.run_id) 'Current operation missing'
    }
    Run-Case 'CLI env parsing' {
        $roots=@(Parse-EnvRoots @('==> Default Extension Search Path','C:\Users\Example\Extensions','==> Extension Search Paths','C:\Custom Path\Extensions','==> Other'))
        Assert-True ($roots.Count -eq 2 -and $roots[1] -eq 'C:\Custom Path\Extensions') 'CLI roots wrong'
        Expect-Error {Parse-EnvRoots @('unrecognized output')}
    }
    Run-Case 'multiple roots prefer existing owned installation' {
        $r1=New-Root 'first'; $r2=New-Root 'second'; $null=Invoke-Deployment $r2 install $realSource
        Assert-True ((Choose-Root @($r1,$r2) update) -eq $r2) 'Wrong root selected'
    }
    Run-Case 'duplicates rejected' {
        $r1=New-Root 'first'; $r2=New-Root 'second'; $null=Invoke-Deployment $r1 install $realSource; $null=Invoke-Deployment $r2 install $realSource
        Expect-Error {Choose-Root @($r1,$r2) update}
    }
    Run-Case 'missing and stale roots' {
        $root=New-Root; $roots=@(Normalize-Roots @($root,(Join-Path $case 'missing'))); Assert-True ($roots.Count -eq 1) 'Stale root selected'
        Expect-Error {Invoke-Deployment (Join-Path $case 'absent') install $realSource}
    }
    Run-Case 'corrupt source rejected' {
        $root=New-Root; $src=New-Payload 'source' '1.0.0'; Set-Content -LiteralPath (Join-Path $src 'resources/ui/Theme.xaml') -Value 'invalid'
        Expect-Error {Invoke-Deployment $root install $src}; Assert-True (!(Test-Path -LiteralPath (Join-Path $root $Identity))) 'Invalid source installed'
    }
    Run-Case 'corrupt inventory rejected' {
        $root=New-Root; $src=New-Payload 'source' '1.0.0'; Set-Content -LiteralPath (Join-Path $src 'tectra-install.json') -Value '{invalid'
        Expect-Error {Invoke-Deployment $root install $src}
    }
    Run-Case 'unexpected source file rejected' {
        $root=New-Root; $src=New-Payload 'source' '1.0.0'; Set-Content -LiteralPath (Join-Path $src 'unexpected.py') -Value 'unexpected'
        Expect-Error {Invoke-Deployment $root install $src}
    }
    Run-Case 'update removes obsolete inventory and preserves preferences' {
        $root=New-Root; $old=New-Payload 'source-old' '1.0.0'; $new=New-Payload 'source-new' '1.0.1'
        $f=Join-Path $old 'obsolete.py'; Set-Content -LiteralPath $f -Value '# old'; $marker=Join-Path $old 'tectra-install.json'; $m=Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
        $m.files=@($m.files)+@([pscustomobject]@{path='obsolete.py';sha256=(Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLowerInvariant()}); $m | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $marker -Encoding UTF8
        $prefs=Join-Path $case 'settings.json'; Set-Content -LiteralPath $prefs -Value 'saved preferences'
        $null=Invoke-Deployment $root install $old; $null=Invoke-Deployment $root update $new
        Assert-True ((Installed-Version $root) -eq '1.0.1') 'Update version wrong'
        Assert-True (!(Test-Path -LiteralPath (Join-Path (Join-Path $root $Identity) 'obsolete.py'))) 'Obsolete file active'
        Assert-True ((Get-Content -LiteralPath $prefs) -eq 'saved preferences') 'Settings changed'
    }
    Run-Case 'failed final verification restores prior version and retains backup' {
        $root=New-Root; $old=New-Payload 'source-old' '1.0.0'; $new=New-Payload 'source-new' '1.0.1'; $null=Invoke-Deployment $root install $old
        Expect-Error {Invoke-Deployment $root update $new {param($target) Set-Content -LiteralPath (Join-Path $target 'resources/ui/Theme.xaml') -Value 'corrupt'}}
        Assert-True ((Installed-Version $root) -eq '1.0.0') 'Previous live version not restored'
        $backup=@(Get-ChildItem -LiteralPath (Join-Path $root '.tectra-roofstudio-deployment') -Directory | Where-Object Name -like 'backup-*')
        Assert-True ($backup.Count -eq 1 -and (Test-OwnedTree $backup[0].FullName).version -eq '1.0.0') 'Verified backup not retained'
    }
    Run-Case 'same version failed final verification restores backup' {
        $root=New-Root; $null=Invoke-Deployment $root install $realSource
        Expect-Error {Invoke-Deployment $root update $realSource {param($target) Set-Content -LiteralPath (Join-Path $target 'resources/ui/Theme.xaml') -Value 'corrupt'}}
        Assert-True ((Installed-Version $root) -eq (Test-OwnedTree $realSource).version) 'Same-version recovery failed'
    }
    Run-Case 'fresh failed final verification leaves no corrupt active extension' {
        $root=New-Root; Expect-Error {Invoke-Deployment $root install $realSource {param($target) Set-Content -LiteralPath (Join-Path $target 'resources/ui/Theme.xaml') -Value 'corrupt'}}
        Assert-True (!(Test-Path -LiteralPath (Join-Path $root $Identity))) 'Invalid extension still active'
    }
    Run-Case 'interrupted move recovered by dedicated command' {
        $root=New-Root; $null=Invoke-Deployment $root install $realSource; $work=Join-Path $root '.tectra-roofstudio-deployment'; $target=Join-Path $root $Identity
        $id=[Guid]::NewGuid().ToString('N'); $stage=Join-Path $work ('stage-'+$id); $old=Join-Path $work ('backup-'+$id); $journal=Join-Path $work 'active.json'; $new=New-Payload 'source-new' '1.0.1'; $null=Copy-VerifiedTree $new $stage
        $record=[pscustomobject]@{schema=1;product=$Product;id=$id;new_digest=(Marker-Digest $stage);old_digest=(Marker-Digest $target);has_old=$true;state='staged'}
        Write-Journal $journal $record 'backup_pending'; Move-Item -LiteralPath $target -Destination $old
        Assert-True ((Choose-Root @($root) recover) -eq $root) 'Recovery root not found'; $null=Invoke-Deployment $root recover $realSource
        Assert-True ((Installed-Version $root) -eq (Test-OwnedTree $realSource).version) 'Interrupted installation not restored'
        Assert-True (Test-Path -LiteralPath $old) 'Backup removed'
    }
    Run-Case 'rollback retains previous backup' {
        $root=New-Root; $old=New-Payload 'source-old' '1.0.0'; $new=New-Payload 'source-new' '1.0.1'; $null=Invoke-Deployment $root install $old; $null=Invoke-Deployment $root update $new; $null=Invoke-Deployment $root rollback $realSource
        Assert-True ((Installed-Version $root) -eq '1.0.0') 'Rollback did not restore old version'
    }
    Run-Case 'tampered marker blocks unsafe quarantine' {
        $root=New-Root; $old=New-Payload 'source-old' '1.0.0'; $new=New-Payload 'source-new' '1.0.1'; $null=Invoke-Deployment $root install $old
        Expect-Error {Invoke-Deployment $root update $new {param($target) Set-Content -LiteralPath (Join-Path $target 'tectra-install.json') -Value 'unknown marker'}}
        $work=Join-Path $root '.tectra-roofstudio-deployment'; Assert-True (Test-Path -LiteralPath (Join-Path $work 'active.json')) 'Recovery evidence lost'
        Assert-True (@(Get-ChildItem -LiteralPath $work -Directory | Where-Object Name -like 'backup-*').Count -eq 1) 'Backup lost'
        Expect-Error {Invoke-Deployment $root recover $realSource}
    }
    Run-Case 'invalid deployment action refused' {
        $root=New-Root; Expect-Error {Invoke-Deployment $root 'invalid' $realSource}; Assert-True (!(Test-Path -LiteralPath (Join-Path $root $Identity))) 'Invalid action deployed'
    }
    Run-Case 'preflight accepts complete current fixture evidence' {
        $id=[Guid]::NewGuid().ToString('N'); $items=@($MandatoryCases | ForEach-Object {[pscustomobject]@{name=$_;status='PASS'}})
        Assert-CompleteFixtures ([pscustomobject]@{schema=1;run_id=$id;results=$items}) $id
    }
    Run-Case 'preflight rejects skipped or failed mandatory fixture' {
        $id=[Guid]::NewGuid().ToString('N'); $items=@($MandatoryCases | ForEach-Object {[pscustomobject]@{name=$_;status='PASS'}})
        $record=[pscustomobject]@{schema=1;run_id=$id;results=$items}; $items[0].status='SKIP'; Expect-Error {Assert-CompleteFixtures $record $id}
        $items[0].status='FAIL'; Expect-Error {Assert-CompleteFixtures $record $id}
    }
    Run-Case 'preflight rejects incomplete duplicate or stale fixture evidence' {
        $id=[Guid]::NewGuid().ToString('N'); $items=@($MandatoryCases | ForEach-Object {[pscustomobject]@{name=$_;status='PASS'}})
        $record=[pscustomobject]@{schema=1;run_id=$id;results=$items}; Expect-Error {Assert-CompleteFixtures $record ([Guid]::NewGuid().ToString('N'))}
        $record.results=@($items | Select-Object -Skip 1); Expect-Error {Assert-CompleteFixtures $record $id}
        $record.results=@($items | Select-Object -Skip 1)+@($items[1]); Expect-Error {Assert-CompleteFixtures $record $id}
    }
    Run-Case 'preflight rejects corrupt or incomplete package inventory' {
        $packageFixture=New-Root 'package'; $fixtureExtension=Join-Path $packageFixture $Identity
        $null=Copy-VerifiedTree $realSource $fixtureExtension
        foreach ($dir in @('installer','tests','releases')) {[IO.Directory]::CreateDirectory((Join-Path $packageFixture $dir)) | Out-Null}
        foreach ($rel in @('installer/Deploy.ps1','installer/Preflight.ps1','installer/ProcessRunner.ps1','installer/ProcessRunner.cs','tests/test_deploy.ps1','tests/test_workflow.ps1','tests/test_process_runner.ps1','tests/test_rc04_c02.ps1','releases/RELEASE_MANIFEST.json')) {[IO.File]::Copy((Join-Path $Package $rel),(Join-Path $packageFixture $rel))}
        $inventory=Join-Path $packageFixture 'releases/FILE_MANIFEST.sha256'
        $lines=@(Get-PlainFiles $packageFixture | ForEach-Object {((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()+'  '+$_.FullName.Substring($packageFixture.Length+1).Replace([IO.Path]::DirectorySeparatorChar,'/'))})
        $lines | Set-Content -LiteralPath $inventory -Encoding UTF8
        $null=Test-PackageIntegrity $packageFixture
        Add-Content -LiteralPath (Join-Path $packageFixture 'installer/Preflight.ps1') -Value '# corrupt'; Expect-Error {Test-PackageIntegrity $packageFixture}
    }
    Run-Case 'atomic report creation repeated updates and prior evidence' {
        $file=Join-Path $case ('report with spaces '+[char]0x00E7+'.json'); $e=New-PreflightEvidence install
        Save-PreflightEvidence $file $e; $e.stage='fixtures'; Save-PreflightEvidence $file $e; $e.stage='discovery'; Save-PreflightEvidence $file $e
        Assert-True ((Get-Content -LiteralPath $file -Raw | ConvertFrom-Json).stage -eq 'discovery') 'Repeated report failed'
        $previous=@(Get-ChildItem -LiteralPath $case -File | Where-Object Name -like '*.previous-*'); Assert-True ($previous.Count -eq 2) 'Prior evidence not retained'
        Assert-True (@(Get-ChildItem -LiteralPath $case -Filter '*.tmp').Count -eq 0) 'Temporary file leaked' 
    }
    Run-Case 'atomic report invalid destination and interrupted write' {
        $file=Join-Path $case 'report.json'; Write-AtomicText $file 'previous'; $orphan=$file+'.interrupted.tmp'; Set-Content -LiteralPath $orphan -Value 'partial'
        Expect-Error {Write-AtomicText '' 'invalid'}; Expect-Error {Write-AtomicText 'relative.json' 'invalid'}; Expect-Error {Write-AtomicText $case 'invalid'}
        Expect-Error {Write-AtomicText (Join-Path $case 'missing/report.json') 'invalid'}
        Assert-True ((Get-Content -LiteralPath $file -Raw) -eq 'previous') 'Previous report changed'
        Write-AtomicText $file 'next'; Assert-True ((Get-Content -LiteralPath $file -Raw) -eq 'next') 'Orphan blocked valid update'
        Assert-True (Test-Path -LiteralPath $orphan) 'Unknown orphan deleted' 
    }
    Run-Case 'journal repeated atomic write retains prior state' {
        $file=Join-Path $case 'active.json'; $record=[pscustomobject]@{state='staged'}; Write-Journal $file $record 'staged'; Write-Journal $file $record 'backup_pending'
        Assert-True ((Get-Content -LiteralPath $file -Raw | ConvertFrom-Json).state -eq 'backup_pending') 'Journal update failed'
        Assert-True (@(Get-ChildItem -LiteralPath $case -Filter '*.previous-*').Count -eq 1) 'Journal backup missing' 
    }
    if ($env:OS -eq 'Windows_NT') {
        Run-Case 'locked report preserves prior and independent fallback' {
        $file=Join-Path $case 'report.json'; Write-AtomicText $file 'previous'; $lock=[IO.File]::Open($file,'Open','ReadWrite','None')
        try {
            $caught=$false; try {Write-AtomicText $file 'next'} catch {$caught=$true; $original=$_; $detail=Get-FailureDetail $original; $fallback=Save-FailureFallback $case ([pscustomobject]@{failure=$detail}); Assert-True (Test-Path -LiteralPath $fallback) 'Fallback absent'; Assert-True ((Get-Content -LiteralPath $fallback -Raw | ConvertFrom-Json).failure.exception_type) 'Original exception type absent'}
            Assert-True $caught 'Locked report unexpectedly changed'
        } finally {$lock.Dispose()}
        Assert-True ((Get-Content -LiteralPath $file -Raw) -eq 'previous') 'Locked prior report lost' 
        }
        Run-Case 'locked source prevents replacement' {
            $root=New-Root; $null=Invoke-Deployment $root install $realSource; $f=Join-Path (Join-Path $root $Identity) 'resources/ui/Theme.xaml'; $lock=[IO.File]::Open($f,'Open','ReadWrite','None')
            try {Expect-Error {Invoke-Deployment $root update $realSource}} finally {$lock.Dispose()}
            Assert-True ((Installed-Version $root) -eq (Test-OwnedTree $realSource).version) 'Locked failure damaged existing installation'
        }
        Run-Case 'directory junction refused' {
            $root=New-Root; $outside=New-Root 'other'; $link=Join-Path $root 'junction'; New-Item -ItemType Junction -Path $link -Target $outside | Out-Null
            try {Expect-Error {Normalize-Roots @($link)}} finally { [IO.Directory]::Delete($link) }
        }
    } else {$script:skipped+=3; foreach ($name in @('locked report preserves prior and independent fallback','locked source prevents replacement','directory junction refused')) {$script:results+=@([pscustomobject]@{name=$name;status='SKIP'})}; Write-Host 'SKIP Windows locked-file and junction fixtures'}
} finally {
    # Never recursively remove a redirected or unexpected fixture tree.
    Assert-PlainPath $testRoot
    if ((Split-Path -Parent $testRoot).TrimEnd([IO.Path]::DirectorySeparatorChar) -ine ([IO.Path]::GetTempPath()).TrimEnd([IO.Path]::DirectorySeparatorChar) -or (Split-Path -Leaf $testRoot) -notmatch '^tectra-test-[a-f0-9]{32}$') {throw 'Unsafe fixture cleanup path'}
    $null=@(Get-PlainFiles $testRoot)
    Remove-Item -LiteralPath $testRoot -Recurse -Force
}
if ($ResultPath) {
    if ($RunId -notmatch '^[a-f0-9]{32}$') {throw 'Invalid preflight run identifier'}
    Assert-PlainPath $ResultPath
    if (Test-Path -LiteralPath $ResultPath) {throw 'Fixture result already exists'}
    [pscustomobject]@{schema=1;run_id=$RunId;results=@($script:results)} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $ResultPath -Encoding UTF8
}
Write-Host "PowerShell fixtures: $script:passed passed; $script:failed failed; $script:skipped skipped"
if ($script:failed) {exit 1}
