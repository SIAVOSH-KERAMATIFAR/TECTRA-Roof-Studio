# Isolated native smoke checks for the imported C02 process runner.
# This is NOT a replacement for the complete product's mandatory installer tests.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($PSVersionTable.PSEdition -ne 'Desktop' -or $PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) {
    throw 'Windows PowerShell 5.1 is required'
}
$repository = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $repository 'TECTRA_RoofStudio/installer/ProcessRunner.cs'
Add-Type -Path $runner -ErrorAction Stop
$engine = Join-Path $PSHOME 'powershell.exe'
if (!(Test-Path -LiteralPath $engine -PathType Leaf)) { throw 'Child PowerShell executable missing' }
function Assert-True([bool]$Condition, [string]$Message) {
    if (!$Condition) { throw $Message }
}
function Invoke-Code([string]$Code, [int]$TimeoutMs = 20000, [int]$Limit = 4096) {
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Code))
    [Tectra.Deployment.ChildProcess]::Run($engine, [string[]]@('-NoProfile','-NonInteractive','-EncodedCommand',$encoded), $TimeoutMs, $Limit)
}
function Assert-Completed($Result, [int]$Expected) {
    Assert-True ($Result.Started -and !$Result.TimedOut -and !$Result.DrainTimedOut -and $Result.Drained -and $Result.TerminationConfirmed) 'Child did not complete and drain'
    Assert-True ($null -ne $Result.ExitCode -and $Result.ExitCode -eq $Expected) 'Exit code mismatch'
    Assert-True ([string]::IsNullOrEmpty($Result.ErrorType)) 'Unexpected native process error'
}
foreach ($i in 1..3) {
    Assert-Completed (Invoke-Code 'exit 0') 0
    Assert-Completed (Invoke-Code 'exit 17') 17
}
$missing = [Tectra.Deployment.ChildProcess]::Run((Join-Path $PSHOME ('missing-'+[Guid]::NewGuid().ToString('N')+'.exe')), [string[]]@(), 1000, 4096)
Assert-True (!$missing.Started -and $null -eq $missing.ExitCode) 'Missing executable incorrectly succeeded'
$large = Invoke-Code 'for($i=0;$i -lt 100;$i++){[Console]::Out.Write(("o"*1024));[Console]::Error.Write(("e"*1024))}'
Assert-Completed $large 0
Assert-True ($large.OutputTruncated -and $large.Stdout.Length -eq 4096 -and $large.Stderr.Length -eq 4096) 'Bounded stream capture failed'
$timeout = Invoke-Code 'Start-Sleep -Seconds 30' 1000
Assert-True ($timeout.Started -and $timeout.TimedOut -and $timeout.TerminationConfirmed -and $timeout.Drained) 'Direct child timeout containment failed'
$root = Join-Path ([IO.Path]::GetTempPath()) ('tectra-ci-'+[Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($root) | Out-Null
$marker = Join-Path $root 'descendant-survived.txt'
$exe = Join-Path $root 'child fixture.exe'
$contained = $false
try {
    Add-Type -TypeDefinition @'
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
public static class TectraSmokeFixture {
    public static int Main(string[] args) {
        string marker = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "descendant-survived.txt");
        if (args.Length != 0 && args[0] == "descendant") {
            Thread.Sleep(7000);
            File.WriteAllText(marker, "descendant survived");
            return 0;
        }
        using (Process child = Process.Start(new ProcessStartInfo(Process.GetCurrentProcess().MainModule.FileName, "descendant") {UseShellExecute=false, CreateNoWindow=true})) {
            Console.WriteLine("spawned");
            Console.Out.Flush();
        }
        return 0;
    }
}
'@ -OutputAssembly $exe -OutputType ConsoleApplication -ErrorAction Stop
    $nested = [Tectra.Deployment.ChildProcess]::Run($exe, [string[]]@(), 2000, 4096)
    $contained = $nested.TerminationConfirmed
    Assert-True ($nested.Started -and $nested.TimedOut -and $nested.TerminationConfirmed -and $nested.Drained -and $nested.ExitCode -eq 0) 'Owned descendant was not contained after parent exit'
    Assert-True ($nested.Stdout -match 'spawned') 'Descendant fixture never spawned'
    Start-Sleep -Seconds 8
    Assert-True (!(Test-Path -LiteralPath $marker)) 'Descendant created marker after timeout'
} finally {
    # Never erase a live fixture directory when containment is uncertain.
    if ($contained) { Remove-Item -LiteralPath $root -Recurse -Force }
    else { Write-Warning 'Isolated fixture directory retained due to unconfirmed containment' }
}
Write-Host 'PASS: standalone Windows PowerShell 5.1 process runner smoke checks'
