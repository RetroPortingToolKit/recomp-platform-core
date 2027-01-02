<# Stage and verify the Windows PE import closure from explicit directories.
Seed the directory with executable files, plugins and the selected SDL runtime.
Use stage_runtime_dlls.ps1 for the command-line interface. #>

# Deliberately NOT setting StrictMode here: this file is dot-sourced into each
# game's make_release.ps1, and a strict-mode change would leak into the caller.

# ---------------------------------------------------------------------------
# Minimal PE reader. Pure .NET so this works on any release host without
# needing objdump/dumpbin on PATH.
# ---------------------------------------------------------------------------

. (Join-Path $PSScriptRoot 'PackageCheck.ps1')
$script:RecompRuntimePolicy = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'RuntimePolicy.json') -Raw | ConvertFrom-Json

function Get-PeInfo {
  <#
    .SYNOPSIS
    Returns @{ Machine = 'x64'|'x86'|'arm64'|'0x...'; Imports = @('KERNEL32.dll', ...) }
    for a PE file, or $null if the file is not a PE image.
  #>
  param([Parameter(Mandatory = $true)][string]$Path)

  $bytes = [IO.File]::ReadAllBytes($Path)
  if ($bytes.Length -lt 0x40) { return $null }
  if ($bytes[0] -ne 0x4D -or $bytes[1] -ne 0x5A) { return $null }   # 'MZ'

  $peOff = [BitConverter]::ToInt32($bytes, 0x3C)
  if ($peOff -le 0 -or ($peOff + 24) -ge $bytes.Length) { return $null }
  if ($bytes[$peOff] -ne 0x50 -or $bytes[$peOff + 1] -ne 0x45) { return $null }  # 'PE'

  $machineId = [BitConverter]::ToUInt16($bytes, $peOff + 4)
  $machine = switch ($machineId) {
    0x014C { 'x86' }
    0x8664 { 'x64' }
    0xAA64 { 'arm64' }
    default { ('0x{0:X4}' -f $machineId) }
  }

  $numSections = [BitConverter]::ToUInt16($bytes, $peOff + 6)
  $optSize = [BitConverter]::ToUInt16($bytes, $peOff + 20)
  $optOff = $peOff + 24
  $optMagic = [BitConverter]::ToUInt16($bytes, $optOff)
  # PE32+ (0x20B) has 16 extra bytes of 64-bit fields before the data
  # directories; PE32 (0x10B) does not.
  $dirOff = $optOff + $(if ($optMagic -eq 0x20B) { 112 } else { 96 })

  $info = @{ Machine = $machine; Imports = @() }
  if (($dirOff + 16) -gt $bytes.Length) { return $info }
  $importRva = [BitConverter]::ToUInt32($bytes, $dirOff + 8)   # directory[1] = import
  if ($importRva -eq 0) { return $info }

  # Section table follows the optional header.
  $sections = @()
  $secOff = $optOff + $optSize
  for ($i = 0; $i -lt $numSections; $i++) {
    $s = $secOff + (40 * $i)
    if (($s + 40) -gt $bytes.Length) { break }
    $sections += [pscustomobject]@{
      VirtualSize    = [BitConverter]::ToUInt32($bytes, $s + 8)
      VirtualAddress = [BitConverter]::ToUInt32($bytes, $s + 12)
      RawSize        = [BitConverter]::ToUInt32($bytes, $s + 16)
      RawPointer     = [BitConverter]::ToUInt32($bytes, $s + 20)
    }
  }

  # RVA -> file offset. Span the larger of virtual/raw size: a section whose
  # VirtualSize is smaller than SizeOfRawData (common for .idata folded into
  # .rdata) would otherwise reject valid RVAs.
  function Convert-RvaToOffset([uint32]$rva) {
    foreach ($s in $sections) {
      $span = [Math]::Max($s.VirtualSize, $s.RawSize)
      if ($rva -ge $s.VirtualAddress -and $rva -lt ($s.VirtualAddress + $span)) {
        $off = $s.RawPointer + ($rva - $s.VirtualAddress)
        if ($off -lt $bytes.Length) { return [int]$off }
        return -1
      }
    }
    return -1
  }

  function Read-CString([int]$offset) {
    if ($offset -lt 0 -or $offset -ge $bytes.Length) { return $null }
    $end = $offset
    while ($end -lt $bytes.Length -and $bytes[$end] -ne 0) { $end++ }
    return [Text.Encoding]::ASCII.GetString($bytes, $offset, $end - $offset)
  }

  $descOff = Convert-RvaToOffset $importRva
  if ($descOff -lt 0) { return $info }

  # IMAGE_IMPORT_DESCRIPTOR is 20 bytes; Name (the DLL string RVA) is at +12.
  # The array is terminated by an all-zero descriptor.
  $names = New-Object Collections.Generic.List[string]
  for ($i = 0; ; $i++) {
    $d = $descOff + (20 * $i)
    if (($d + 20) -gt $bytes.Length) { break }
    $nameRva = [BitConverter]::ToUInt32($bytes, $d + 12)
    if ($nameRva -eq 0) { break }
    $name = Read-CString (Convert-RvaToOffset $nameRva)
    if ([string]::IsNullOrWhiteSpace($name)) { break }
    if ($name -match '[:\\/]' -or $name -in @('.', '..')) { throw "Invalid PE import in ${Path}: $name" }
    $names.Add($name)
    if ($i -gt 4096) { break }   # malformed table guard
  }

  $info.Imports = $names.ToArray()
  return $info
}

# ---------------------------------------------------------------------------
# OS-provided classification
# ---------------------------------------------------------------------------

function Test-SystemDll {
  <#
    .SYNOPSIS
    True when an import is provided by Windows itself and must NOT be shipped.

    The target baseline and API sets belong to Windows. Never treat a CRT
    installed on the build host as part of a clean player installation.
  #>
  param([Parameter(Mandatory = $true)][string]$Name)

  if ($Name -match $script:RecompRuntimePolicy.api -or $Name -match $script:RecompRuntimePolicy.system) { return $true }
  if ($Name -match $script:RecompRuntimePolicy.redistributable) { return $false }
  $sys32 = Join-Path $env:SystemRoot 'System32'
  return (Test-Path -LiteralPath (Join-Path $sys32 $Name) -PathType Leaf)
}

# ---------------------------------------------------------------------------
# Stage enumeration
# ---------------------------------------------------------------------------

function Get-StagedPeFile {
  <#
    .SYNOPSIS
    Every .exe/.dll under the stage, recursively.

    .DESCRIPTION
    Extension filtering is done in the pipeline rather than with
    Get-ChildItem -Include: under PowerShell 5.1, -Include is silently ignored
    when the directory is supplied via -LiteralPath, which would make both the
    closure walk and the verification pass sweep non-PE payload (assets, .lua,
    .toml) and report it as corrupt.
  #>
  param(
    [Parameter(Mandatory = $true)][string]$StageDir,
    [string]$EntryPoint
  )

  if ($EntryPoint) {
    # A local build directory also contains compiler probes and dependency
    # build trees. Only follow the requested executable's flat runtime set.
    $stage = [IO.Path]::GetFullPath($StageDir).TrimEnd('\', '/')
    $entry = [IO.Path]::GetFullPath($EntryPoint)
    if (-not [string]::Equals([IO.Path]::GetDirectoryName($entry), $stage,
        [StringComparison]::OrdinalIgnoreCase)) {
      throw "Runtime entry point must be directly inside StageDir: $EntryPoint"
    }
    $seen = New-Object Collections.Generic.HashSet[string] ([StringComparer]::OrdinalIgnoreCase)
    $queue = New-Object Collections.Generic.Queue[string]
    $queue.Enqueue($entry)
    while ($queue.Count -gt 0) {
      $path = $queue.Dequeue()
      if (-not $seen.Add($path)) { continue }
      Get-Item -LiteralPath $path -ErrorAction Stop
      $pe = Get-PeInfo -Path $path
      if (-not $pe) { continue }
      foreach ($dep in $pe.Imports) {
        $candidate = Join-Path $stage $dep
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
          $queue.Enqueue($candidate)
        }
      }
    }
    return
  }

  Get-ChildItem -LiteralPath $StageDir -File -Recurse |
    Where-Object { $_.Extension -eq '.exe' -or $_.Extension -eq '.dll' }
}

# ---------------------------------------------------------------------------
# Closure staging
# ---------------------------------------------------------------------------

function Get-FileSha256([string]$Path) {
  # Not Get-FileHash: Windows PowerShell started from PowerShell 7 inherits its
  # module path and does not find that command.
  $stream = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite, Delete')
  $sha = [Security.Cryptography.SHA256]::Create()
  try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
  finally { $stream.Dispose(); $sha.Dispose() }
}

function Publish-RuntimeDll {
  <#
    .SYNOPSIS
    Put one DLL into a stage directory that other stagers may be filling too.

    .DESCRIPTION
    Every executable of a build folder stages its own closure after linking,
    and the build tool links them in parallel, so several processes find the
    same DLL missing at once. Copying onto the shared name then fails with a
    sharing violation, or hands another process a half-written image. Copy to
    a private name and rename: the DLL appears whole or not at all, and losing
    the race to an identical file is success.
  #>
  param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$Destination
  )

  $Destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
  $private = "$Destination.$PID.tmp"
  try {
    Copy-Item -LiteralPath $Source -Destination $private -Force
    $want = Get-FileSha256 $private
    for ($attempt = 1; ; $attempt++) {
      try {
        [IO.File]::Move($private, $Destination)
        return
      } catch [IO.IOException] {
        # Published by another stager (or, by a plain copy, still being
        # written: unreadable or not yet identical for a moment).
        $have = try { Get-FileSha256 $Destination } catch { $null }
        if ($have -eq $want) { return }
        if ($attempt -ge 50) {
          throw "Cannot stage $Destination from ${Source}: $($_.Exception.Message)"
        }
        Start-Sleep -Milliseconds 100
      }
    }
  } finally {
    if (Test-Path -LiteralPath $private) { Remove-Item -LiteralPath $private -Force }
  }
}

function Get-RecompLoaderRoots($Files) {
  $dirs = New-Object Collections.Generic.HashSet[string] ([StringComparer]::OrdinalIgnoreCase)
  foreach ($file in $Files) {
    if ($file.Extension -eq '.exe') { [void]$dirs.Add($file.DirectoryName) }
  }
  return ,$dirs
}

function Get-RecompLoaderDirectory($Path, $StageDir, $Roots) {
  # A nested helper executable needs its own DLLs. Plugins without their
  # own executable use the nearest owning application directory.
  $dir = [IO.Path]::GetDirectoryName($Path)
  while ($dir -and $dir -ne $StageDir -and -not $Roots.Contains($dir)) {
    $dir = [IO.Path]::GetDirectoryName($dir)
  }
  if ($dir) { return $dir }
  return $StageDir
}

function Copy-RuntimeDllClosure {
  <#
    .SYNOPSIS
    Walk the import graph of every PE already in $StageDir and copy the full
    transitive set of non-OS dependencies in from $SearchDirs.

    .DESCRIPTION
    Throws when a dependency cannot be found in any search directory - an
    incomplete package must fail the build, not ship. Returns the list of DLL
    file names that were added, so the caller can log/diff them.
  #>
  param(
    [Parameter(Mandatory = $true)][string]$StageDir,
    [AllowEmptyCollection()][string[]]$SearchDirs = @(),
    [string]$EntryPoint
  )

  $dirs = @($SearchDirs | Where-Object { $_ -and (Test-Path -LiteralPath $_) })
  $StageDir = (Get-Item -LiteralPath $StageDir -ErrorAction Stop).FullName

  $seen = New-Object Collections.Generic.HashSet[string] ([StringComparer]::OrdinalIgnoreCase)
  $queue = New-Object Collections.Generic.Queue[string]
  $added = New-Object Collections.Generic.List[string]

  # NB: Get-ChildItem -Include is silently ignored when the path is passed via
  # -LiteralPath (PowerShell 5.1), so filter on the extension explicitly.
  $staged = @(Get-StagedPeFile -StageDir $StageDir -EntryPoint $EntryPoint)
  $roots = Get-RecompLoaderRoots $staged
  foreach ($f in $staged) {
    [void]$seen.Add($f.FullName)
    $queue.Enqueue($f.FullName)
  }
  if ($queue.Count -eq 0) {
    throw "Copy-RuntimeDllClosure: no .exe/.dll staged under $StageDir"
  }

  while ($queue.Count -gt 0) {
    $path = $queue.Dequeue()
    $pe = Get-PeInfo -Path $path
    if (-not $pe) { continue }

    $loader = Get-RecompLoaderDirectory $path $StageDir $roots
    foreach ($dep in $pe.Imports) {
      $destination = Join-Path $loader $dep
      if ($seen.Contains($destination) -or (Test-SystemDll -Name $dep)) { continue }

      $source = $null
      foreach ($d in $dirs) {
        $candidate = Join-Path $d $dep
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $source = $candidate; break }
      }
      if (-not $source) {
        throw ("Unresolved runtime dependency '$dep' required by " +
          "$([IO.Path]::GetFileName($path)). Searched: $($dirs -join ', '). " +
          'Shipping without it produces 0xC0000135 on a clean machine, or ' +
          '0xC000007B if the player has a 32-bit copy on PATH.')
      }

      if (-not [string]::Equals([IO.Path]::GetFullPath($source),
          [IO.Path]::GetFullPath($destination), [StringComparison]::OrdinalIgnoreCase)) {
        Publish-RuntimeDll -Source $source -Destination $destination
        $added.Add($dep)
      }
      [void]$seen.Add($destination)
      $queue.Enqueue($destination)
    }
  }

  return $added.ToArray()
}

function Assert-RuntimeDllClosure {
  <#
    .SYNOPSIS
    Verify the staged package is self-contained and uniformly one architecture.
    A whole stage is checked by recomp_closure.py, as in the package writers.
    With -EntryPoint only a program in a build folder is checked, on this computer.

    .DESCRIPTION
    Re-reads the staged tree rather than trusting the copy pass, so a stale
    stage directory or a hand-edited zip layout is caught too. Two invariants:

      1. every non-OS import of every staged PE is present in the stage
      2. every staged PE has the same machine type

    Invariant 2 is what a hand-maintained DLL list can never check: a 32-bit
    DLL dropped into an x64 package is precisely the 0xC000007B failure.
  #>
  param(
    [Parameter(Mandatory = $true)][string]$StageDir,
    [string]$ExpectedMachine = 'x64',
    [string]$EntryPoint
  )

  $StageDir = (Get-Item -LiteralPath $StageDir -ErrorAction Stop).FullName
  $staged = @(Get-StagedPeFile -StageDir $StageDir -EntryPoint $EntryPoint)
  $roots = Get-RecompLoaderRoots $staged
  if ($staged.Count -eq 0) {
    throw "Assert-RuntimeDllClosure: no .exe/.dll staged under $StageDir"
  }

  $present = New-Object Collections.Generic.HashSet[string] ([StringComparer]::OrdinalIgnoreCase)
  foreach ($f in $staged) { [void]$present.Add($f.FullName) }

  $problems = New-Object Collections.Generic.List[string]
  foreach ($f in $staged) {
    $pe = Get-PeInfo -Path $f.FullName
    if (-not $pe) { $problems.Add("$($f.Name): not a valid PE image"); continue }

    if ($pe.Machine -ne $ExpectedMachine) {
      $problems.Add("$($f.Name): machine $($pe.Machine), expected $ExpectedMachine")
    }
    if (-not $EntryPoint) { continue }
    $loader = Get-RecompLoaderDirectory $f.FullName $StageDir $roots
    foreach ($dep in $pe.Imports) {
      if ($present.Contains((Join-Path $loader $dep))) { continue }
      if (Test-SystemDll -Name $dep) { continue }
      $problems.Add("$($f.Name): imports '$dep', which is neither staged nor OS-provided")
    }
  }

  if ($problems.Count -gt 0) {
    throw ("Release stage is not self-contained:`n  " + ($problems -join "`n  "))
  }
  if (-not $EntryPoint) { Assert-RecompPackage -StageDir $StageDir | Out-Null }

  return $staged.Count
}
