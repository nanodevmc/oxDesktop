$ErrorActionPreference = 'Stop'
$result = Join-Path $env:RUNNER_TEMP 'ox-libs.env.ready'
if (Test-Path -LiteralPath $result) {
  Remove-Item -LiteralPath $result -Force
}
python (Join-Path $PSScriptRoot 'ci_windows_libs_parts.py') restore
if ($LASTEXITCODE -ne 0) { throw 'ThirdParty cache restore failed' }
if (!(Test-Path -LiteralPath $result)) { throw 'ThirdParty cache result is missing' }
