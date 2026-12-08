# Additional adversarial checks against the candidate installer in a private fixture package.
param([Parameter(Mandatory=$true)][string]$Fixture)
$ErrorActionPreference='Stop'
. (Join-Path $Fixture 'installer/Deploy.ps1') -LibraryOnly
$root=Join-Path ([IO.Path]::GetTempPath()) ('tectra-workflow-'+[Guid]::NewGuid().ToString('N'))
Assert-PlainPath $root
if (Test-Path -LiteralPath $root) {throw 'Unexpected fixture root'}
[IO.Directory]::CreateDirectory($root)|Out-Null
function Check($condition,[string]$message) {if (!$condition) {throw $message}}
function Alter-Marker([string]$Folder) {
    $p=Join-Path $Folder 'tectra-install.json'
    $m=Get-Content -LiteralPath $p -Raw -Encoding UTF8|ConvertFrom-Json
    $m.version='99.0.0'; $m|ConvertTo-Json -Depth 10|Set-Content -LiteralPath $p -Encoding UTF8
}
try {
    # Existing file, missing descendant and directory ancestry must remain
    # supported by the optimized .NET path guard; no writes via a reparse point.
    Assert-PlainPath $root
    $regular=Join-Path $root 'regular.txt'
    [IO.File]::WriteAllText($regular,'guard fixture')
    Assert-PlainPath $regular
    Assert-PlainPath (Join-Path $root 'not-created/child.txt')
    $link=Join-Path $root 'junction'
    $safeDir=Join-Path $root 'directory'
    [IO.Directory]::CreateDirectory($safeDir)|Out-Null
    $null=New-Item -ItemType Junction -Path $link -Target $safeDir
    try {
        $blocked=$false
        try {Assert-PlainPath (Join-Path $link 'not-created.txt')} catch {$blocked=$_.Exception.Message -like 'Reparse point refused:*'}
        Check $blocked 'Path guard accepted descendant of reparse point'
    } finally {[IO.Directory]::Delete($link)}
    Write-Host 'PASS path guard existing/missing paths and nested junction refusal'
    $expected=Marker-Digest $Source
    $copy=Join-Path $root 'copy'; $null=Copy-VerifiedTree $Source $copy $expected
    Check ((Marker-Digest $copy) -ceq $expected) 'Verified copy differs'
    Write-Host 'PASS exact expected identity copy'
    Alter-Marker $copy
    $null=Test-OwnedTree $copy
    $newStage=Join-Path $root 'new-stage'; $refused=$false
    try {$null=Copy-VerifiedTree $copy $newStage $expected} catch {$refused=($_.Exception.Message -ceq 'Verified tree identity changed')}
    Check ($refused -and !(Test-Path -LiteralPath $newStage)) 'Different valid source identity reached stage'
    Write-Host 'PASS changed valid source refused before staging'
    $refused=$false
    try {$null=Assert-VerifiedTreeIdentity $copy $expected} catch {$refused=($_.Exception.Message -ceq 'Verified tree identity changed')}
    Check $refused 'Different valid staged identity passed'
    Write-Host 'PASS changed valid staged identity refused before move'
    $localBase=Join-Path $root 'local'; $local=Join-Path $localBase 'TECTRA/RoofStudio'
    [IO.Directory]::CreateDirectory($local)|Out-Null
    $guard=Join-Path $local 'a007-model-operation.json'; [IO.File]::WriteAllText($guard,'unresolved fixture')
    $destination=Join-Path $root 'registered'; [IO.Directory]::CreateDirectory($destination)|Out-Null
    $script:discovered=$false
    foreach ($mode in @('install','update','rollback','recover')) {
        $rc=Invoke-DeploymentWorkflow $mode $localBase {$script:discovered=$true; $destination} {'CONFIRM'} $true
        Check ($rc -eq 1 -and !$script:discovered -and !(Test-Path -LiteralPath (Join-Path $destination $Identity))) 'Unresolved operation did not block deployment'
        Check ([IO.File]::ReadAllText($guard) -ceq 'unresolved fixture') 'Model-operation guard altered'
    }
    Write-Host 'PASS unresolved model operation blocks every deployment mode'
    Check ((Marker-Digest $Source) -ceq $expected) 'Original fixture source changed'
    Write-Host 'PASS 4/4 additional A007 installer checks'
} finally {
    Assert-PlainPath $root
    if ((Split-Path -Parent $root).TrimEnd([IO.Path]::DirectorySeparatorChar) -ine ([IO.Path]::GetTempPath()).TrimEnd([IO.Path]::DirectorySeparatorChar) -or (Split-Path -Leaf $root) -notmatch '^tectra-workflow-[a-f0-9]{32}$') {throw 'Unsafe fixture cleanup'}
    $null=@(Get-PlainFiles $root); Remove-Item -LiteralPath $root -Recurse -Force
}
