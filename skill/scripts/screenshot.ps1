[CmdletBinding()]
param(
    [string] $Session,

    [string] $OutputPath,

    [ValidateSet("png", "jpeg")]
    [string] $Format = "png",

    [ValidateRange(0, 100)]
    [int] $Quality = 80,

    [string] $Selector,

    [string] $DaemonUrl = "http://127.0.0.1:10086",

    [ValidateRange(1, 300)]
    [int] $TimeoutSec = 30
)

# Build only the options supported by the selected image format.
$actionArgs = [ordered]@{ format = $Format }
if ($Format -eq "jpeg") {
    $actionArgs.quality = $Quality
}
if ($Selector) {
    $actionArgs.selector = $Selector
}

$body = [ordered]@{
    action = "screenshot"
    args = $actionArgs
}
if ($Session) {
    $body.session = $Session
}

$json = $body | ConvertTo-Json -Depth 20 -Compress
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

try {
    $response = Invoke-RestMethod `
        -Method Post `
        -Uri "$DaemonUrl/command" `
        -ContentType "application/json; charset=utf-8" `
        -Body ([System.Text.Encoding]::UTF8.GetBytes($json)) `
        -TimeoutSec $TimeoutSec
}
catch {
    $message = Get-WebBridgeErrorMessage $_ "Kimi WebBridge screenshot request failed:"
    throw $message.Substring(0, [Math]::Min($message.Length, 240))
}

if ($null -ne $response.ok -and -not $response.ok) {
    [string] $message = if ($response.error) { $response.error } else { "Kimi WebBridge screenshot failed." }
    throw $message.Substring(0, [Math]::Min($message.Length, 240))
}

# New daemons save screenshots locally; older ones return base64 image data.
if ($response.data.path) {
    $daemonPath = [string] $response.data.path
    try {
        $sourcePath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath(
            $daemonPath
        )
    } catch { $sourcePath = $null }
    if (-not $sourcePath -or -not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
        if (-not $response.data.data) {
            if ($Selector) {
                throw "Element capture saved on daemon host: $daemonPath. Use artifact.py receive with send-base64 there to preserve the crop."
            }
            $body.action = "cdp"
            $body.args = @{ method = "Page.captureScreenshot"; params = $actionArgs }
            try {
                $response = Invoke-RestMethod -Method Post -Uri "$DaemonUrl/command" `
                    -ContentType "application/json; charset=utf-8" `
                    -Body ([System.Text.Encoding]::UTF8.GetBytes(($body | ConvertTo-Json -Depth 20 -Compress))) `
                    -TimeoutSec $TimeoutSec
            }
            catch {
                throw "Inline capture failed. Use artifact.py receive with send-base64 for $daemonPath."
            }
            if ($response.ok -eq $false -or -not $response.data.data) {
                throw "Inline capture unavailable. Use artifact.py receive with send-base64 for $daemonPath."
            }
        }
        $sourcePath = $null
    }

    if ($sourcePath -and -not $OutputPath) {
        $sourcePath
        return
    }
}

$privateDefaultOutput = -not $OutputPath
if ($privateDefaultOutput) {
    $outputDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ("kimi-webbridge-screenshots-" + [System.Guid]::NewGuid().ToString("N"))
    if ([System.Environment]::OSVersion.Platform -ne [System.PlatformID]::Win32NT) {
        $privateDirectoryMode = [System.IO.UnixFileMode]::UserRead -bor
            [System.IO.UnixFileMode]::UserWrite -bor
            [System.IO.UnixFileMode]::UserExecute
        [System.IO.Directory]::CreateDirectory($outputDirectory, $privateDirectoryMode) | Out-Null
    }
    else {
        New-Item -ItemType Directory -Path $outputDirectory | Out-Null
    }
    $extension = if ($Format -eq "jpeg") { "jpg" } else { "png" }
    $OutputPath = Join-Path $outputDirectory "screenshot.$extension"
}

$resolvedOutputPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
$parentDirectory = Split-Path -Parent $resolvedOutputPath
if ($parentDirectory) {
    New-Item -ItemType Directory -Path $parentDirectory -Force | Out-Null
}

# Normalize both protocol versions to one local output path.
if ($sourcePath) {
    Copy-Item -LiteralPath $sourcePath -Destination $resolvedOutputPath -Force
}
else {
    $encodedImage = $response.data.data
    if (-not $encodedImage) {
        throw "Kimi WebBridge returned neither a screenshot path nor image data."
    }

    $imageBytes = [System.Convert]::FromBase64String($encodedImage)
    if ($privateDefaultOutput -and [System.Environment]::OSVersion.Platform -ne [System.PlatformID]::Win32NT) {
        $fileOptions = [System.IO.FileStreamOptions]::new()
        $fileOptions.Mode = [System.IO.FileMode]::CreateNew
        $fileOptions.Access = [System.IO.FileAccess]::Write
        $fileOptions.Share = [System.IO.FileShare]::None
        $fileOptions.UnixCreateMode = [System.IO.UnixFileMode]::UserRead -bor [System.IO.UnixFileMode]::UserWrite
        $outputStream = [System.IO.File]::Open($resolvedOutputPath, $fileOptions)
        try {
            $outputStream.Write($imageBytes, 0, $imageBytes.Length)
        }
        finally {
            $outputStream.Dispose()
        }
    }
    else {
        [System.IO.File]::WriteAllBytes($resolvedOutputPath, $imageBytes)
    }
}

$resolvedOutputPath
