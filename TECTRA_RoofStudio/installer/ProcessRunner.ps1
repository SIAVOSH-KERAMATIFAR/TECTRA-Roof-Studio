# Shared process service. Raw streams stay in memory and never enter reports.
function Invoke-OwnedChild([string]$Executable,[string[]]$Arguments,[int]$TimeoutMs) {
    try {
    Assert-PlainPath $Executable
    if (!(Test-Path -LiteralPath $Executable -PathType Leaf) -or [IO.Path]::GetExtension($Executable) -ine '.exe') {throw 'Child executable unavailable'}
    if (-not ('Tectra.Deployment.ChildProcess' -as [type])) {
        $runner=Join-Path $Package 'installer/ProcessRunner.cs'; Assert-PlainPath $runner
        Add-Type -Path $runner -ErrorAction Stop
    }
    $result=[Tectra.Deployment.ChildProcess]::Run($Executable,$Arguments,$TimeoutMs,65536)
    if ($result.Started -and (!$result.TerminationConfirmed -or !$result.Drained)) {$script:UnsafeOwnedChild=$true}
    return $result
    } catch {
        return [pscustomobject]@{Started=$false;TimedOut=$false;DrainTimedOut=$false;NativeError=0;Drained=$false;TerminationConfirmed=$false;ExitCode=$null;ElapsedMs=0;OutputTruncated=$false;ErrorType=$_.Exception.GetType().FullName;Stdout='';Stderr=''}
    }
}
function New-ChildEvidence($Child) {
    # Only structured categories and lengths: never persist CLI paths or raw streams.
    $safe=@(); foreach ($line in ($Child.Stderr -split "`r?`n")) {
        if ($line -match '^\s*\+ CategoryInfo\s*:\s*([A-Za-z]{1,32}):' -and $Matches[1] -cin @('NotSpecified','OpenError','CloseError','DeviceError','DeadlockDetected','InvalidArgument','InvalidData','InvalidOperation','InvalidResult','InvalidType','MetadataError','NotImplemented','NotInstalled','ObjectNotFound','OperationStopped','OperationTimeout','SyntaxError','ParserError','PermissionDenied','ResourceBusy','ResourceExists','ResourceUnavailable','ReadError','WriteError','SecurityError','ProtocolError','ConnectionError','AuthenticationError','LimitsExceeded','QuotaExceeded','NotEnabled')) {$safe+=('CategoryInfo: '+$Matches[1])}
        if ($safe.Count -ge 8) {break}
    }
    $outcome=if (!$Child.Started) {'launch_failed'} elseif ($Child.TimedOut) {'process_timeout'} elseif ($Child.DrainTimedOut) {'drain_timeout'} elseif (!$Child.TerminationConfirmed) {'termination_unconfirmed'} elseif (!$Child.Drained) {'drain_failed'} elseif ($null -eq $Child.ExitCode) {'exit_unavailable'} elseif ($Child.ErrorType) {'process_error'} elseif ($Child.ExitCode -ne 0) {'nonzero_exit'} else {'exited_zero'}
    [pscustomobject]@{outcome=$outcome;started=$Child.Started;timed_out=$Child.TimedOut;drain_timed_out=$Child.DrainTimedOut;native_error=$Child.NativeError;drained=$Child.Drained;termination_confirmed=$Child.TerminationConfirmed;exit_code=$Child.ExitCode;elapsed_ms=$Child.ElapsedMs;output_truncated=$Child.OutputTruncated;error_type=$Child.ErrorType;stdout_chars=$Child.Stdout.Length;stderr_chars=$Child.Stderr.Length;safe_output=@($safe);validation='pending'}
}
function Assert-ChildSuccess($Child) {
    if (!$Child.Started -or $Child.TimedOut -or $Child.DrainTimedOut -or !$Child.Drained -or !$Child.TerminationConfirmed -or $null -eq $Child.ExitCode -or $Child.ExitCode -ne 0 -or $Child.ErrorType) {throw 'Child process execution or exit verification failed'}
}
