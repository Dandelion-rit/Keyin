$ErrorActionPreference = 'Stop'
$utf8 = [Text.UTF8Encoding]::new($false, $true)

function Get-KeyinResponse {
    $reader = [IO.StreamReader]::new([Console]::OpenStandardInput(), $utf8)
    $event = ConvertFrom-Json -InputObject $reader.ReadToEnd()
    # Missing, false and "0" would all pass a coercing integer comparison.
    if ($event -isnot [pscustomobject] -or
        $event.PSObject.Properties.Name -cnotcontains 'hookEventName' -or
        $event.hookEventName -isnot [string] -or $event.hookEventName -cne 'PreInvocation' -or
        $event.PSObject.Properties.Name -cnotcontains 'invocationNum' -or
        ($event.invocationNum -isnot [int] -and $event.invocationNum -isnot [long]) -or
        $event.invocationNum -ne 0) {
        return '{}'
    }

    $skill = Join-Path (Split-Path -Parent $PSScriptRoot) 'skills\keyin\SKILL.md'
    $text = [IO.File]::ReadAllText($skill, $utf8)
    $parts = $text -csplit '<!-- turn -->|<!-- /turn -->'
    if ($parts.Count -ne 3 -or [string]::IsNullOrWhiteSpace($parts[1]) -or
        $text.IndexOf('<!-- turn -->') -lt 0 -or
        $text.IndexOf('<!-- /turn -->') -le $text.IndexOf('<!-- turn -->')) {
        return '{}'
    }
    $rules = $parts[1].Trim().Replace("`r`n", "`n")
    $message = "Keyin 每轮入口已触发。`n$rules`n需要转印或设置小时模式时读取：$skill"
    $step = @{ systemMessage = @{ systemMessage = $message } }
    return ConvertTo-Json -InputObject @{ injectSteps = @($step) } -Depth 5 -Compress
}

try {
    $json = Get-KeyinResponse
} catch {
    $json = '{}'
}
$bytes = $utf8.GetBytes($json)
[Console]::OpenStandardOutput().Write($bytes, 0, $bytes.Length)
exit 0
