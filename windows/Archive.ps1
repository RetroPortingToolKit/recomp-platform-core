. (Join-Path $PSScriptRoot 'PackageCheck.ps1')

function Get-RecompEmptyDirectories([string]$Stage) {
    foreach ($dir in Get-ChildItem -LiteralPath $Stage -Directory -Recurse | Sort-Object FullName) {
        if (!(Get-ChildItem -LiteralPath $dir.FullName -Force | Select-Object -First 1)) {
            (Get-StageRelativePath $Stage $dir.FullName) + '/'
        }
    }
}

function Get-StageRelativePath([string]$stage, [string]$path) {
  return $path.Substring($stage.Length).TrimStart('\', '/').Replace('\', '/')
}

function Assert-ReleaseArchive([string]$zip, [string]$stage, [switch]$IncludeEmptyDirectories) {
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $expected = @{}
  foreach ($file in Get-ChildItem -LiteralPath $stage -Recurse -File) {
    $relative = Get-StageRelativePath $stage $file.FullName
    $expected[$relative] = $file.FullName
  }

  if ($IncludeEmptyDirectories) {
    foreach ($name in Get-RecompEmptyDirectories $stage) { $expected[$name] = $null }
  }
  $archive = [System.IO.Compression.ZipFile]::OpenRead($zip)
  try {
    $seen = @{}
    foreach ($entry in $archive.Entries) {
      if ($entry.FullName.Contains('\')) {
        throw "release archive contains a non-portable Windows path: $($entry.FullName)"
      }
      $relative = $entry.FullName
      if ($relative.StartsWith('/') -or $relative -match '(^|/)\.\.(/|$)') {
        throw "release archive contains unsafe path: $relative"
      }
      if ($seen.ContainsKey($relative)) {
        throw "release archive contains duplicate path: $relative"
      }
      $seen[$relative] = $true
      if (-not $expected.ContainsKey($relative)) {
        throw "release archive contains unstaged payload: $relative"
      }

      if ([string]::IsNullOrEmpty($entry.Name)) {
        if ($entry.Length -ne 0) { throw "Nonempty directory record: $relative" }
        continue
      }
      $sha = [System.Security.Cryptography.SHA256]::Create()
      $stream = $entry.Open()
      try {
        $archiveHash = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
        # Not Get-FileHash: Windows PowerShell started from PowerShell 7 does not find it.
        $stream.Dispose()
        $stream = [IO.File]::OpenRead($expected[$relative])
        $stageHash = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
      } finally {
        $stream.Dispose()
        $sha.Dispose()
      }
      if ($archiveHash -ne $stageHash) {
        throw "release archive content differs from staging: $relative"
      }
    }
    $missing = @($expected.Keys | Where-Object { -not $seen.ContainsKey($_) })
    if ($missing.Count -ne 0) {
      throw "release archive is missing staged payload: $($missing -join ', ')"
    }
  } finally {
    $archive.Dispose()
  }
}


function New-VerifiedReleaseArchive([string]$Stage, [string]$Zip, [switch]$IncludeEmptyDirectories,
                                    [hashtable]$PlayerSupplied = @{}) {
    Assert-RecompPackage -StageDir $Stage -PlayerSupplied $PlayerSupplied | Out-Null
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $full = [IO.Path]::GetFullPath($Stage).TrimEnd('\') + '\'
    $temporary = $Zip + '.partial-' + [guid]::NewGuid().ToString('N')
    try {
        $archive = [IO.Compression.ZipFile]::Open($temporary, [IO.Compression.ZipArchiveMode]::Create)
        try {
            if ($IncludeEmptyDirectories) {
                foreach ($name in Get-RecompEmptyDirectories $Stage) { [void]$archive.CreateEntry($name) }
            }
            foreach ($file in Get-ChildItem -LiteralPath $Stage -Recurse -File | Sort-Object FullName) {
                $relative = Get-StageRelativePath $Stage $file.FullName
                [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,$file.FullName,$relative,[IO.Compression.CompressionLevel]::Optimal) | Out-Null
            }
        } finally { $archive.Dispose() }
        Assert-ReleaseArchive $temporary $Stage -IncludeEmptyDirectories:$IncludeEmptyDirectories
        if (Test-Path -LiteralPath $Zip) { [IO.File]::Replace($temporary,$Zip,[NullString]::Value) }
        else { [IO.File]::Move($temporary,$Zip) }
    } finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
    }
}
