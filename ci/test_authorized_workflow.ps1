# Test-only: the actual production workflow, not an isolated-probe bypass.
# Synthetic authorization exists only in this CI temporary package.
param([Parameter(Mandatory=$true)][string]$Package,[Parameter(Mandatory=$true)][string]$ReviewPackage)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -cne 'true') {throw 'Synthetic authorization test is CI-only'}
$Package=[IO.Path]::GetFullPath($Package)
$ReviewPackage=[IO.Path]::GetFullPath($ReviewPackage)
$runner=[IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd([IO.Path]::DirectorySeparatorChar)
if ((Split-Path -Parent $Package) -ine $runner -or (Split-Path -Leaf $Package) -cne 'tectra-synthetic-controlled' -or (Split-Path -Parent $ReviewPackage) -ine $runner -or (Split-Path -Leaf $ReviewPackage) -cne 'tectra-integrated-candidate') {throw 'Unexpected test package roots'}
$scriptPath=Join-Path $PSScriptRoot 'test_installed_controlled.py'
. (Join-Path $Package 'installer/Deploy.ps1') -LibraryOnly
$root=Join-Path ([IO.Path]::GetTempPath()) ('tectra-workflow-'+[Guid]::NewGuid().ToString('N'))
Assert-PlainPath $root
if (Test-Path -LiteralPath $root) {throw 'Unexpected existing test directory'}
$null=[IO.Directory]::CreateDirectory($root)
$localBase=Join-Path $root 'local'
$destination=Join-Path $root 'registered root'
$null=[IO.Directory]::CreateDirectory($localBase)
$null=[IO.Directory]::CreateDirectory($destination)
try {
    $config=Join-Path $root 'pyRevit_config.ini'
    $json=ConvertTo-Json -InputObject @($destination) -Compress
    Set-Content -LiteralPath $config -Value @('[core]',('userextensions='+$json)) -Encoding UTF8
    $rc=Invoke-DeploymentWorkflow install $localBase {
        $roots=@(Get-ConfirmedConfigRoots $config $destination {'CONFIRM'})
        if ($roots.Count -ne 1 -or $roots[0] -ine $destination) {throw 'Test discovery escaped private destination'}
        $roots
    } {'CONFIRM'} $false
    if ($rc -ne 0) {
        # Only structured process metadata from this CI-created private root.
        $evidencePath=Join-Path $localBase 'TECTRA/RoofStudio/compatibility.json'
        if (Test-Path -LiteralPath $evidencePath -PathType Leaf) {
            $evidence=Get-Content -LiteralPath $evidencePath -Raw -Encoding UTF8|ConvertFrom-Json
            foreach ($name in @('fixture_process','native_process','workflow_process')) {
                $child=$evidence.$name
                if ($child) {
                    Write-Host ('FAILED PREFLIGHT '+$name+': '+($child|Select-Object outcome,elapsed_ms,exit_code,timed_out,termination_confirmed,drained,validation,stdout_chars,stderr_chars|ConvertTo-Json -Compress))
                }
            }
        }
        throw 'Production workflow did not succeed in private test root'
    }
    $target=Join-Path $destination $Identity
    $null=Test-OwnedTree $target
    if ((Marker-Digest $target) -cne (Marker-Digest $Source)) {throw 'Installed marker differs from synthetic package'}
    $local=Join-Path $localBase 'TECTRA/RoofStudio'
    & python -B $scriptPath $target $local (Join-Path $ReviewPackage $Identity)
    if ($LASTEXITCODE -ne 0) {throw 'Actual installed runtime authorization gate rejected compatibility evidence'}
    Write-Host 'PASS actual authorized production workflow with nested native safety gates and installed runtime gate; synthetic CI only'
} finally {
    Assert-PlainPath $root
    Remove-Item -LiteralPath $root -Recurse -Force
}
