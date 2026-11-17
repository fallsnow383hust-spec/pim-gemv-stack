param(
    [Parameter(Mandatory)][ValidateSet('prepare','model','streams')] [string]$Mode,
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Identity
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$runtime = (Resolve-Path -LiteralPath (Join-Path $repo '.runtime')).Path
$prior = Join-Path $runtime 'failed-20261117-1906'
$marker = Join-Path $runtime 'attempt-r2.json'
if ($Mode -eq 'prepare') {
    if (Test-Path -LiteralPath $marker) { throw 'r2 has already been prepared' }
    if ((Test-Path -LiteralPath (Join-Path $runtime 'selected.jsonl.zst')) -or
        (Test-Path -LiteralPath (Join-Path $repo 'reports/qwen72b-sampled-20261117/capture-receipt.json'))) {
        throw 'An accepted capture must be preserved in place'
    }
    foreach ($name in @('model-process.json','trace-receiver-process.json','trace-bridge-process.json','collection-process.json')) {
        $receipt = Join-Path $runtime $name
        if (Test-Path -LiteralPath $receipt) {
            $old = Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json
            $proc = Get-Process -Id $old.pid -ErrorAction SilentlyContinue
            if ($null -ne $proc -and [Math]::Abs(($proc.StartTime - ([DateTimeOffset]::Parse($old.start).LocalDateTime)).TotalSeconds) -lt 5) {
                throw "A first-attempt process is still active: $name"
            }
        }
    }
    if (-not (Test-Path -LiteralPath $prior)) { New-Item -Path $prior -ItemType Directory | Out-Null }
    $resolvedPrior = (Resolve-Path -LiteralPath $prior).Path
    if ([IO.Path]::GetDirectoryName($resolvedPrior) -ne $runtime) { throw 'Unexpected archive directory' }
    $names=@('selected.jsonl.zst.partial','trace-receiver-failure.json','trace-receiver.json','trace-receiver-process.json',
        'trace-bridge-process.json','trace-bridge.err','trace-bridge.log','trace-mount-bridge.json',
        'model-process.json','model-bridge.json','model.err','model.log','receiver.err','receiver.log',
        'collection-process.json','collection-status.json','collection.err','collection.log','weights-progress.json')
    foreach ($name in $names) {
        $file = Join-Path $runtime $name
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { continue }
        $entry = Get-Item -LiteralPath $file
        $target = [IO.Path]::GetFullPath((Join-Path $resolvedPrior $name))
        if ($entry.Directory.FullName -ne $runtime -or [IO.Path]::GetDirectoryName($target) -ne $resolvedPrior -or
            $entry.Length -gt 8MB -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            (Test-Path -LiteralPath $target)) { throw "Unexpected failure evidence path or size: $name" }
        Move-Item -LiteralPath $entry.FullName -Destination $target
    }
    [pscustomobject]@{prior='failed-20261117-1906';time=(Get-Date -Format o)} | ConvertTo-Json | Set-Content -LiteralPath $marker -Encoding utf8
    return
}
if (-not (Test-Path -LiteralPath $marker)) { throw 'Preserve the first attempt before starting r2' }
function Start-Client([string]$Name,[string]$Script,[string[]]$RoleArgs) {
    $record=Join-Path $runtime ($Name+'-r2-process.json')
    if (Test-Path -LiteralPath $record) { throw "$Name is already registered for r2" }
    $scriptFile=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot $Script)).Path
    $identityFile=(Resolve-Path -LiteralPath $Identity).Path
    $arguments=@('-B','-X','utf8',('"'+$scriptFile+'"')) + $RoleArgs + @('--identity',('"'+$identityFile+'"'))
    $process=Start-Process -FilePath $Python -ArgumentList $arguments -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime ($Name+'-r2.log')) -RedirectStandardError (Join-Path $runtime ($Name+'-r2.err'))
    [pscustomobject]@{pid=$process.Id;start=(Get-Date -Format o)} | ConvertTo-Json | Set-Content -LiteralPath $record -Encoding utf8
    Get-Content -LiteralPath $record
}
if ($Mode -eq 'model') { Start-Client 'model' 'read_only_mount.py' @() }
if ($Mode -eq 'streams') {
    Start-Client 'receiver' 'receive_trace.py' @()
    Start-Client 'trace-bridge' 'read_only_mount.py' @('--trace')
    Start-Client 'collector' 'collect_results.py' @()
}
