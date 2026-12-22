# Native runner regressions, invoked by the mandatory RC04 C02 gate.
$ErrorActionPreference='Stop'
. (Join-Path (Split-Path -Parent $PSScriptRoot) 'installer/Deploy.ps1') -LibraryOnly
$engine=Join-Path $PSHOME 'powershell.exe'
if (!(Test-Path -LiteralPath $engine -PathType Leaf)) {throw 'Windows PowerShell 5.1 required'}
function Check($condition,[string]$message) {if (!$condition) {throw $message}}
function Run-Code([string]$code,[int]$timeout=20000) {
    $encoded=[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
    Invoke-OwnedChild $engine @('-NoProfile','-NonInteractive','-EncodedCommand',$encoded) $timeout
}
function Reject($result) {
    $rejected=$false; try {Assert-ChildSuccess $result} catch {$rejected=$true}; Check $rejected 'Unsafe process result accepted'
}
foreach ($i in 1..3) {
    $r=Run-Code 'exit 0'; Assert-ChildSuccess $r; Check ($r.ExitCode -eq 0) 'Immediate exit zero missing'
    $r=Run-Code 'exit 17'; Check ($r.ExitCode -eq 17) 'Nonzero exit missing'; Reject $r
}
$r=[pscustomobject]@{Started=$true;TimedOut=$false;Drained=$true;TerminationConfirmed=$true;ExitCode=$null;ErrorType=''}; Reject $r
$r=Invoke-OwnedChild (Join-Path $PSHOME 'missing-tectra-test.exe') @() 1000; Check (!$r.Started -and $null -eq $r.ExitCode) 'Launch failure misreported'; Reject $r
$r=Run-Code 'Start-Sleep -Seconds 30' 1000; Check ($r.TimedOut -and $r.TerminationConfirmed) 'Timeout termination not confirmed'; Reject $r
$r=Run-Code 'for($i=0;$i -lt 200;$i++){[Console]::Out.Write(("x"*1024));[Console]::Error.Write(("y"*1024))}'
Assert-ChildSuccess $r; Check ($r.OutputTruncated -and $r.Stdout.Length -eq 65536 -and $r.Stderr.Length -eq 65536) 'Streams not bounded or not drained'
$root=Join-Path ([IO.Path]::GetTempPath()) ('tectra-process-'+[Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($root)|Out-Null
$file=Join-Path $root ('a space '+[char]0x03A9+'.ps1')
try {
    [IO.File]::WriteAllText($file,('param([string]$Value)' + [Environment]::NewLine + '[Console]::Write($Value); exit 0'))
    $r=Invoke-OwnedChild $engine @('-NoProfile','-NonInteractive','-File',$file,'-Value','two words') 20000
    Assert-ChildSuccess $r; Check ($r.Stdout -ceq 'two words') 'Argument or Unicode path lost'
    $detail=New-ChildEvidence $r; Check ($null -eq $detail.PSObject.Properties['Stdout']) 'Raw output leaked'
    # Compile a real argv/descendant fixture using the same PS5.1 Add-Type compiler.
    $exe=Join-Path $root 'runner argv fixture.exe'
    Add-Type -TypeDefinition @'
using System;
using System.Diagnostics;
using System.Text;
using System.Threading;
public static class TectraArgvFixture {
 public static int Main(string[] args) {
  if(args.Length>0 && args[0]=="sleep-child") {Thread.Sleep(30000); Console.WriteLine("child finished");return 0;}
  if(args.Length>0 && args[0]=="spawn-child") {
   using(Process p=Process.Start(new ProcessStartInfo(Process.GetCurrentProcess().MainModule.FileName,"sleep-child") {UseShellExecute=false,CreateNoWindow=true})) {Console.WriteLine(p.Id); Console.Out.Flush();}
   return 0;
  }
  foreach(string a in args) Console.WriteLine(Convert.ToBase64String(Encoding.UTF8.GetBytes(a)));
  return 0;
 }
}
'@ -OutputAssembly $exe -OutputType ConsoleApplication
    $argsToTest=@('', 'plain', 'embedded"quote', 'trailing\', 'space trailing\', ('unicode '+[char]0x03A9))
    $r=Invoke-OwnedChild $exe $argsToTest 20000; Assert-ChildSuccess $r
    $expected=@($argsToTest|ForEach-Object {[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($_))}) -join "`r`n"
    Check ($r.Stdout -ceq ($expected+"`r`n")) 'Actual Windows argv round trip failed'
    $r=Invoke-OwnedChild $exe @('spawn-child') 3000
    Check ($r.TimedOut -and $r.TerminationConfirmed -and $r.Drained -and $r.ExitCode -eq 0) 'Descendant containment or preserved direct exit code failed'
    Reject $r
} finally {
    if (!$script:UnsafeOwnedChild) {Assert-PlainPath $root; $null=@(Get-PlainFiles $root); Remove-Item -LiteralPath $root -Recurse -Force}
    else {Write-Warning 'Process fixture tree retained; containment proof failed'}
}
Write-Host 'PASS RC04 direct process runner regressions'
