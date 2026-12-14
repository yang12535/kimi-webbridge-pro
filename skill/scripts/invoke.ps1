<#
.SYNOPSIS
Send a typed JSON command to Kimi WebBridge.

.DESCRIPTION
Core argument schemas: navigate(url, newTab, group_title), find_tab(url, active),
list_browser_tabs(), attach_tab(tabId), find(query), read_page(max_chars, start, frame),
wait(text, text_gone, selector, frame), mark_tab(keep), finish_browser_work(workId, -Force),
click(selector), fill(selector, value), evaluate(code), and upload(selector, files).
Read references/protocol.md for the full version-dependent action contract.

.EXAMPLE
./invoke.ps1 -Session demo -Action evaluate -ActionArgs @{ code = "document.title" } -DryRun
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string] $Action,

    [object] $ActionArgs = @{},

    [string] $ArgsFile,

    [string] $OutputPath,

    [string] $Session,

    [string] $DaemonUrl = "http://127.0.0.1:10086",

    [ValidateRange(1, 300)]
    [int] $TimeoutSec = 30,

    [switch] $DryRun,

    [switch] $Force
)

if ($Action -eq "close_session" -and -not $Force) {
    throw "Refusing close_session without -Force; verify every tab is task-owned."
}

if (-not $PSBoundParameters.ContainsKey("TimeoutSec") -and $Action -eq "navigate") {
    $TimeoutSec = 45
}
if ($Action -eq "close_session" -and $Force) {
    Write-Warning "Forced close_session can close every tab attached to this session. Run list_tabs first and verify they are task-owned."
}

if ($ArgsFile) {
    $hasInlineArgs = $false
    if ($null -ne $ActionArgs) {
        if ($ActionArgs -is [System.Collections.IDictionary]) {
            $hasInlineArgs = $ActionArgs.Count -gt 0
        }
        else {
            $hasInlineArgs = $true
        }
    }
    if ($hasInlineArgs) {
        throw "Use either -ActionArgs or -ArgsFile, not both."
    }
    if (-not (Test-Path -LiteralPath $ArgsFile -PathType Leaf)) {
        throw "Arguments file not found: $ArgsFile"
    }
    $argsJson = Get-Content -LiteralPath $ArgsFile -Raw -Encoding UTF8
    if ([string]::IsNullOrWhiteSpace($argsJson)) {
        throw "Arguments file is empty: $ArgsFile"
    }
    try {
        $ActionArgs = $argsJson | ConvertFrom-Json
    }
    catch {
        throw "Arguments file must contain valid UTF-8 JSON: $($_.Exception.Message)"
    }
    if ($null -eq $ActionArgs -or $ActionArgs -is [array] -or $ActionArgs -is [string] -or $ActionArgs -is [ValueType]) {
        throw "Arguments file must contain a JSON object."
    }
}

if ($null -eq $ActionArgs -or
    $ActionArgs -is [array] -or
    $ActionArgs -is [string] -or
    $ActionArgs -is [ValueType] -or
    -not ($ActionArgs -is [System.Collections.IDictionary] -or $ActionArgs -is [pscustomobject])) {
    throw "Action arguments must be a JSON-like object (for example, a hashtable or PSCustomObject)."
}

$lifecycle = $Action -in @("mark_tab", "finish_browser_work")
if ($lifecycle -and [string]::IsNullOrWhiteSpace($Session)) {
    throw "Lifecycle actions require -Session."
}
if ($Action -eq "finish_browser_work") {
    if (-not $Force) { throw "Refusing finish_browser_work without -Force." }
    if ($ActionArgs.workId -isnot [string] -or [string]::IsNullOrWhiteSpace($ActionArgs.workId)) {
        throw "finish_browser_work requires a nonempty workId."
    }
}

# Keep the daemon envelope consistent across every action.
$body = [ordered]@{
    action = $Action
    args = $ActionArgs
}

if ($Session) {
    $body.session = $Session
}

# Send explicit UTF-8 bytes so non-ASCII input survives Windows PowerShell.
$json = $body | ConvertTo-Json -Depth 20 -Compress
if ($DryRun) {
    $json
    return
}

function Get-WebBridgeErrorMessage {
    param(
        [System.Management.Automation.ErrorRecord] $ErrorRecord,
        [string] $Fallback
    )

    if ($ErrorRecord.ErrorDetails -and -not [string]::IsNullOrWhiteSpace($ErrorRecord.ErrorDetails.Message)) {
        return $ErrorRecord.ErrorDetails.Message
    }

    $response = $ErrorRecord.Exception.Response
    if ($response -and $response.Content) {
        try {
            $body = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
            if (-not [string]::IsNullOrWhiteSpace($body)) {
                return $body
            }
        }
        catch {
            # Fall back to the Windows PowerShell response stream path below.
        }
    }

    if ($response -and $response.GetResponseStream) {
        $stream = $response.GetResponseStream()
        if ($stream) {
            $reader = New-Object System.IO.StreamReader($stream)
            try {
                $body = $reader.ReadToEnd()
            }
            finally {
                $reader.Dispose()
            }
            if (-not [string]::IsNullOrWhiteSpace($body)) {
                return $body
            }
        }
    }

    return "$Fallback $($ErrorRecord.Exception.Message)"
}

if ($lifecycle) {
    $status = Invoke-RestMethod -Uri "$DaemonUrl/status" -TimeoutSec $TimeoutSec -ErrorAction Stop
    $cap = $status.capabilities.tab_lifecycle
    if (($cap -isnot [int] -and $cap -isnot [long]) -or $cap -ne 1) {
        throw "Lifecycle unavailable (requires capabilities.tab_lifecycle=1). Leave tabs open."
    }
}

$binaryAction = $Action -in @("screenshot", "save_as_pdf", "cdp")
$hint = "Response omitted to protect model context. Use screenshot.py for captures or -OutputPath for JSON. Transfer files with artifact.py receive and send-base64."
try {
    $response = Invoke-RestMethod `
        -Method Post `
        -Uri "$DaemonUrl/command" `
        -ContentType "application/json; charset=utf-8" `
        -Body ([System.Text.Encoding]::UTF8.GetBytes($json)) `
        -TimeoutSec $TimeoutSec
}
catch {
    $message = Get-WebBridgeErrorMessage $_ "Kimi WebBridge command request failed:"
    if ($binaryAction -and $message.Length -gt 4096) { throw $hint }
    throw $message
}

if ($null -ne $response.ok -and -not $response.ok) {
    $message = if ($response.error) { $response.error } else { "Kimi WebBridge command failed." }
    if ($binaryAction -and $message.Length -gt 4096) { throw $hint }
    throw $message
}

$result = $response | ConvertTo-Json -Depth 50 -Compress
if ($OutputPath) {
    $path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
    [System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($path)) | Out-Null
    [System.IO.File]::WriteAllText($path, $result)
    $path
}
elseif ($binaryAction -and ($result.Length -gt 4096 -or $response.data.data -is [string])) {
    $hint
}
else {
    $result
}

if ($lifecycle -and ($response.ok -ne $true -or $response.data.success -ne $true -or
    $response.data.stale -or $response.data.failedTabs.Count -gt 0)) {
    throw "Lifecycle action failed, stale or incomplete. Inspect the reply before retrying."
}
