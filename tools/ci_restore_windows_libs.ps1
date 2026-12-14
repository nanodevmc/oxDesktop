# Runs in a separate pwsh process while the runner restores tdesktop/out.
# Publish both variables atomically. The launching step's GITHUB_ENV expires
# as soon as it exits, so only the joining step may update the runner.
$ErrorActionPreference = 'Stop'
# A missing cache release is an expected cache miss. PowerShell 7.4+ can turn
# non-zero native command exits into terminating errors when the preference is
# enabled; keep `gh release download/view` failures on the explicit fallback
# path below instead of aborting before it publishes LIBS_CACHE_HIT=false.
$PSNativeCommandUseErrorActionPreference = $false
$result = Join-Path $env:RUNNER_TEMP 'ox-libs.env'
$archive = "$env:OX_LIBS_ARCHIVE"
Write-Host "ThirdParty cache key: $env:OX_LIBS_KEY"
# Own release first, then (in forks) the upstream release, then any
# repositories the owner trusts via the CI_CACHE_FALLBACK_REPOS
# variable (comma-separated owner/name). Their archives are prebuilt
# binaries, so only list repositories you trust.
$sources = @($env:GH_REPO)
if ($env:GH_REPO -ne $env:CI_CACHE_UPSTREAM) { $sources += $env:CI_CACHE_UPSTREAM }
$sources += @("$env:CI_CACHE_FALLBACK_REPOS".Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$sources = @($sources | Select-Object -Unique)
$archiveSource = $null
# Same key in the single-solid-block format of older workflows:
# used when the parallel one is not published yet, and then
# republished in the parallel format by the publish step.
$singleBlock = $archive -replace '\.mt\.7z$', '.7z'
foreach ($source in $sources) {
  foreach ($candidate in @($archive, $singleBlock)) {
    Get-ChildItem -Filter "$candidate.*" -File -ErrorAction SilentlyContinue |
      Remove-Item -Force -ErrorAction SilentlyContinue
    try {
      $null = & gh release download ci-cache -R $source --pattern "$candidate.*" --dir . 2>&1
    } catch {
      # Missing release assets and optional fallback repositories are cache
      # misses. Keep going so the Actions Cache path can still recover.
      Write-Host "Release cache lookup failed for $candidate in ${source}: $_"
    }
    if (Test-Path "$candidate.complete") {
      $archiveSource = if ($candidate -ne $archive) { 'release-single-block' } elseif ($source -eq $env:GH_REPO) { 'release' } else { "release:$source" }
      $archive = $candidate
      Write-Host "Found ThirdParty cache $candidate in $source."
      break
    }
  }
  if ($archiveSource) { break }
  Write-Host "No ThirdParty cache for this key in $source."
}
if (-not $archiveSource) {
  # A whole-tree fingerprint changes when any dependency input changes. Do not
  # turn that into a cold build of every dependency: restore the most recent
  # compatible win64 archive as a seed. prepare.py stores and checks an
  # independent content key for each library, so it rebuilds only stale stages.
  foreach ($source in $sources) {
    $releaseJson = & gh release view ci-cache -R $source --json assets 2>$null
    if ($LASTEXITCODE -ne 0) { continue }
    $releaseAssets = $releaseJson | ConvertFrom-Json
    $previousAssets = @($releaseAssets.assets |
      Where-Object { $_.name -like 'oxDesktop-ThirdParty-win64-*.mt.7z.complete' } |
      ForEach-Object { $_.name })
    foreach ($complete in ($previousAssets | Sort-Object -Descending)) {
      $candidate = $complete -replace '\.complete$', ''
      if ($candidate -eq $env:OX_LIBS_ARCHIVE) { continue }
      Get-ChildItem -Filter "$candidate.*" -File -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue
      try {
        $null = & gh release download ci-cache -R $source --pattern "$candidate.*" --dir . 2>&1
      } catch {
        Write-Host "Previous-key cache lookup failed for $candidate in ${source}: $_"
      }
      if ((Test-Path "$candidate.001") -and (Test-Path "$candidate.complete")) {
        $archive = $candidate
        $archiveSource = "release-previous:$source"
        Write-Host "Using previous ThirdParty archive $candidate from $source as an incremental seed."
        break
      }
      Get-ChildItem -Filter "$candidate.*" -File -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue
    }
    if ($archiveSource) { break }
  }
}
if (-not $archiveSource) {
  $archiveSource = 'release'
  try {
    $known = @(& gh release view ci-cache -R $env:GH_REPO --json assets --jq '.assets[].name | select(endswith(".complete")) | select(startswith("oxDesktop-ThirdParty-win64-"))' 2>$null)
  } catch {
    Write-Host "Could not list optional release cache assets: $_"
    $known = @()
  }
  Write-Host "ThirdParty archives in ${env:GH_REPO}: $(if ($known) { $known -join ', ' } else { 'none' })"
  Write-Host 'The key changes when Telegram/build/prepare, ThirdParty, lib_webrtc or cmake change; this run rebuilds and publishes it.'
}
$global:LASTEXITCODE = 0
if (-not ((Test-Path "$archive.001") -and (Test-Path "$archive.complete")) -and
    "$env:OX_LIBS_KEY" -eq '0b12a1b55e96-374422e02d47-52636e86eaa4-ada205bf82f6-7ceca3019b47-3fcd4ae699e2') {
  # One-time promotion: this exact input fingerprint is the v4
  # archive produced by the preceding FFmpeg 8.1.4 run.
  $legacyArchive = 'oxDesktop-ThirdParty-win64-v4.7z'
  $null = & gh release download ci-cache -R $env:GH_REPO --pattern "$legacyArchive.*" --dir . 2>&1
  $global:LASTEXITCODE = 0
  if ((Test-Path "$legacyArchive.001") -and (Test-Path "$legacyArchive.complete")) {
    $archive = $legacyArchive
    $archiveSource = 'legacy-release'
  }
}
if ((Test-Path "$archive.001") -and (Test-Path "$archive.complete")) {
  $expectedVolumes = [int](Get-Content "$archive.complete" -Raw).Trim()
  $volumes = @(Get-ChildItem -Filter "$archive.*" -File | Where-Object { $_.Extension -match '^\.\d{3}$' })
  if ($volumes.Count -ne $expectedVolumes) { throw "ThirdParty cache is missing volumes" }
  Write-Host "Found prebuilt libraries in release! Extracting..."
  $sw = [Diagnostics.Stopwatch]::StartNew()
  7z x "$archive.001" -y -mmt=on | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "Failed to extract ThirdParty cache" }
  Write-Host "Extracted in $([int]$sw.Elapsed.TotalSeconds) s."
  Get-ChildItem -Filter "$archive.*" -File -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue
  $qtDir = Join-Path $env:GITHUB_WORKSPACE 'Libraries\win64\Qt-6.12.0'
  if (Test-Path $qtDir) {
    Get-ChildItem -Path "$qtDir\lib\cmake" -Filter "*Targets*.cmake" -Recurse | ForEach-Object {
      $content = Get-Content $_.FullName -Raw
      $patterns = @('\$\{_IMPORT_PREFIX\}\/([^"]+\.obj)', '((?:lib|plugins)[^"]*?objects-[^"]+\.obj)')
      foreach ($pat in $patterns) {
        $matches = [regex]::Matches($content, $pat)
        foreach ($m in $matches) {
          $rel = if ($m.Groups.Count -gt 1) { $m.Groups[1].Value } else { $m.Value }
          $relPath = $rel.Replace('/', '\').TrimStart('\')
          $fullPath = Join-Path $qtDir $relPath
          if (-not (Test-Path $fullPath)) {
            throw "ThirdParty cache is incomplete: missing $relPath"
          }
        }
      }
    }
  }
  "LIBS_CACHE_HIT=true" >> $result
  "LIBS_SOURCE=$archiveSource" >> $result
} else {
  Write-Host "Prebuilt libraries not found in release, will use Actions Cache fallback."
  Get-ChildItem -Filter "$archive.*" -File | Remove-Item -Force
  "LIBS_CACHE_HIT=false" >> $result
  "LIBS_SOURCE=none" >> $result
}
Move-Item -LiteralPath $result -Destination "$result.ready"
