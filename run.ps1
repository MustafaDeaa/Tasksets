param(
    [Parameter(Position = 0)]
    [ValidateSet('monitor', 'report', 'chart', 'loadtest', 'dashboard')]
    [string]$Action = 'monitor',
    [int]$Samples = 0,
    [double]$Interval = 1.0
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw 'Python Launcher (py) was not found. Install Python 3 from python.org and enable the launcher.'
}

switch ($Action) {
    'monitor' {
        $arguments = @('-3', 'netdiag.py', '--interval', $Interval)
        if ($Samples -gt 0) { $arguments += @('--samples', $Samples) }
        & py @arguments
    }
    'report'   { & py -3 report.py }
    'chart'    { & py -3 chart.py }
    'loadtest' { & py -3 loadtest.py }
    'dashboard' { & py -3 dashboard.py }
}
