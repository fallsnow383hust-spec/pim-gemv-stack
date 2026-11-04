# Attach to the existing system unit. The operator entry point can also start it once.
param([switch]$StartIfAbsent, [switch]$WindowsArchive, [switch]$ServerRam, [switch]$ServiceStream)

$ErrorActionPreference = 'Stop'
$project = 'C:\pim_gemv'
if (@(@($WindowsArchive,$ServerRam,$ServiceStream) | Where-Object { $_ }).Count -gt 1) { throw 'Choose one capture run' }
$runName = if ($ServiceStream) { 'qwen32b-timing-input-v4' } elseif ($ServerRam) { 'qwen32b-timing-input-v3' } elseif ($WindowsArchive) { 'qwen32b-timing-input-v2' } else { 'qwen32b-timing-input-v1' }
$profileOptions = @()
if ($WindowsArchive) { $profileOptions = @('--windows-archive') }
if ($ServerRam) { $profileOptions = @('--server-ram') }
if ($ServiceStream) { $profileOptions = @('--service-stream') }
$out = Join-Path $project "reports\$runName"
$python = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
$profileScript = 'C:/pim_gemv/experiments/qwen32b-capture/timing_profile.py'
$serverRoot = "/home/xfy/projects/pim-gemv-stack-stage512-20260927/$runName"
$sshOptions = @('-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/feiya/.ssh/id_ed25519_codex_pim_server','pim-server')
$transport = Join-Path $out 'qwen32b-first-v1-transport.json'
$utf8 = [Text.UTF8Encoding]::new($false)
function Save-NewJson($name, $obj) {
    $path = Join-Path $out $name
    $stream = [IO.File]::Open($path, 'CreateNew', 'Write', 'None')
    try {
        $data = $utf8.GetBytes(($obj | ConvertTo-Json -Depth 12) + [Environment]::NewLine)
        $stream.Write($data, 0, $data.Length)
    } finally { $stream.Dispose() }
}
function Remote-State([string]$operation) {
    $remoteCommand = (@('python3 -B -', $operation) + $profileOptions) -join ' '
    $answer = Get-Content -Raw -Encoding UTF8 (Join-Path $PSScriptRoot 'timing_service_check.py') | & ssh @sshOptions $remoteCommand
    if ($LASTEXITCODE -ne 0) { throw "Server identity check failed ($operation)" }
    return ($answer | ConvertFrom-Json)
}
function Identity([int]$processId, [string]$expected) {
    $w = Get-CimInstance Win32_Process -Filter "ProcessId=$processId"
    $p = Get-Process -Id $processId
    if ($w.CommandLine -cne $expected) { throw "Unexpected command for $processId" }
    $cim = $w.CreationDate.ToUniversalTime().Ticks
    $start = $p.StartTime.ToUniversalTime().Ticks
    if ([Math]::Abs($start - $cim) -ge 10 -or $p.ProcessorAffinity.ToInt64() -ne 4) { throw "Unexpected start time or CPU for $processId" }
    return [ordered]@{pid=$processId; parent=$w.ParentProcessId; command=$w.CommandLine; cim_utc_ticks="$cim"; start_utc_ticks="$start"; affinity=4}
}
$state = Remote-State 'state'
if ($state.failures.Count) { throw "Capture failure recorded: $($state.failures -join ', ')" }
if ($state.requested) {
    $result = if (Test-Path -LiteralPath $transport) { Get-Content -Raw -LiteralPath $transport | ConvertFrom-Json }
    $status = if ($result) { $result.status } else { 'unknown' }
    Write-Output "Capture request already exists. Server: $($state.unit.ActiveState). Windows transport: $status."
    if ($status -eq 'failed') {
        $guardPath = Join-Path $out 'qwen32b-first-v1-transport-guard.json'
        if (Test-Path -LiteralPath $guardPath) {
            $guard = Get-Content -Raw -LiteralPath $guardPath | ConvertFrom-Json
            Write-Output $guard.error
            if ($null -ne $guard.resource.available) { Write-Output ('Windows available memory at stop: {0:F2} GiB.' -f ($guard.resource.available / 1GB)) }
        }
        Write-Output "Selected frames received: $($result.streams.selected.frames). $($result.error)"
        exit 1
    }
    exit 0
}
$deadline = if ($ServiceStream) { '2026-11-04T09:32:00Z' } else { '2026-11-03T12:23:00Z' }
if ($state.expired -or [DateTime]::UtcNow -ge [DateTimeOffset]::Parse($deadline).UtcDateTime) { throw "Capture deadline expired ($deadline)" }
if ((Test-Path -LiteralPath (Join-Path $out 'receiver-admission.json')) -or (Test-Path -LiteralPath $transport)) {
    throw 'A receiver was already admitted. Inspect its handshake and request before continuing.'
}
if ($StartIfAbsent -and $state.unit.LoadState -eq 'not-found' -and $state.unit.ActiveState -eq 'inactive' -and -not $state.once) {
    & ssh -t -o BatchMode=yes -o ConnectTimeout=12 -i 'C:/Users/feiya/.ssh/id_ed25519_codex_pim_server' pim-server "python3 -B $serverRoot/reference_round2.py --start"
    if ($LASTEXITCODE -ne 0) { throw 'System service start did not complete. Check the server message above.' }
    $state = Remote-State 'state'
}
if ($state.unit.ActiveState -ne 'active') { throw "Cannot attach: server is $($state.unit.ActiveState), once marker=$($state.once)." }
$initEnd = [DateTime]::UtcNow.AddSeconds(30)
while ((-not $state.once -or -not $state.controller_recorded -or ($ServiceStream -and -not $state.listener_ready)) -and [DateTime]::UtcNow -lt $initEnd) {
    Start-Sleep -Seconds 1
    $state = Remote-State 'state'
    if ($state.unit.ActiveState -ne 'active' -or $state.failures.Count) { throw 'Controller initialization failed' }
}
$ready = Remote-State 'ready'
if ($ready.unit.InvocationID -notmatch '^[0-9a-f]{32}$') { throw 'Missing system invocation' }
$prior = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe' OR Name='ssh.exe'" |
    Where-Object { $_.CommandLine -match 'timing_profile\.py.*(receive|audit)|round2_capture_io\.py.*(receive|audit)|qwen32b-[^ ]+/stream_bridge\.py' })
if ($prior.Count -or (Test-Path -LiteralPath $transport)) { throw 'Inspect existing receiver or transport receipt' }
$memory = & $python -B -X utf8 $profileScript admit @profileOptions
if ($LASTEXITCODE -ne 0) { throw 'Windows resource preflight failed before receiver launch' }
Save-NewJson 'receiver-admission.json' @{server=$ready;windows_available_bytes=[long]$memory}
$receiverArgs = (@('-B','-X','utf8',$profileScript,'receive') + $profileOptions) -join ' '
$p = Start-Process -FilePath $python -ArgumentList $receiverArgs -PassThru -WindowStyle Hidden -WorkingDirectory $project -RedirectStandardOutput (Join-Path $out 'receiver-stdout.log') -RedirectStandardError (Join-Path $out 'receiver-stderr.log')
$end = [DateTime]::UtcNow.AddSeconds(35)
do {
    Start-Sleep -Milliseconds 300
    if ($p.HasExited) { throw 'Receiver exited before handshake; see receiver-stderr.log' }
    if (Test-Path -LiteralPath $transport) { $t = Get-Content -Raw -LiteralPath $transport | ConvertFrom-Json }
} until ($t.status -eq 'receiving' -or [DateTime]::UtcNow -ge $end)
if ($t.status -ne 'receiving' -or $t.local_pid -ne $p.Id -or $t.handshake.protocol -ne 'qwen32b-gzip-frames-v1' -or ($t.handshake.streams -join ',') -ne 'selected' -or $t.handshake.queue_max_bytes -ne 16777216) { throw 'Selected-only handshake failed' }
$r = Identity $p.Id ('"' + $python + '" ' + $receiverArgs)
$cmd = 'ssh -T -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -i C:/Users/feiya/.ssh/id_ed25519_codex_pim_server pim-server "python3 -B ' + $serverRoot + '/stream_bridge.py ' + $serverRoot + '/qwen32b-first-v1 selected"'
if ($ServiceStream) {
    $cmd = 'ssh -T -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -i C:/Users/feiya/.ssh/id_ed25519_codex_pim_server -W 127.0.0.1:' + $ready.listener.port + ' pim-server'
}
$s = Identity $t.ssh_pid $cmd
if ($s.parent -ne $r.pid) { throw 'SSH parent mismatch' }
Save-NewJson 'handshake-verified.json' @{receiver=$r;ssh=$s;handshake=$t.handshake;invocation=$ready.unit.InvocationID}
if ($ServiceStream -and ($t.handshake.invocation_id -cne $ready.unit.InvocationID -or $t.handshake.token_sha256 -cne $ready.listener.token_sha256)) { throw 'Wrong service stream identity' }
$ack = Remote-State ('request ' + $ready.unit.InvocationID)
Save-NewJson 'capture-request-receipt.json' $ack
Write-Output 'Capture requested. This window will wait for the single receiver and audit the result.'
$p.WaitForExit()
& $python -B -X utf8 (Join-Path $PSScriptRoot 'finish-timing-input.py') @profileOptions
exit $LASTEXITCODE
