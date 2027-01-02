# PowerShell entry to recomp_closure.py, the one check for every finished package.

function Get-RecompPython {
  # $env:RECOMP_PYTHON, then PATH. The Microsoft Store alias answers no version.
  $names = if ($env:RECOMP_PYTHON) { @($env:RECOMP_PYTHON) } else { @('python3', 'python', 'py') }
  foreach ($name in $names) {
    foreach ($command in @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
      $version = try { & $command.Source --version 2>$null } catch { $null }
      if ("$version" -match '^Python 3\.(\d+)' -and [int]$Matches[1] -ge 10) { return $command.Source }
    }
  }
  throw 'The package check needs Python 3.10 or newer on PATH, or its path in RECOMP_PYTHON.'
}

function Assert-RecompPackage {
  <#
    .SYNOPSIS
    Refuse a staged package whose programs need a library that is not there.

    .PARAMETER PlayerSupplied
    @{ 'name.dll' = 'why the player has to install it' }. Say so in the README.
  #>
  param(
    [Parameter(Mandatory = $true)][string]$StageDir,
    [hashtable]$PlayerSupplied = @{}
  )
  $stage = (Get-Item -LiteralPath $StageDir -ErrorAction Stop).FullName
  $list = @(foreach ($name in $PlayerSupplied.Keys) { '--player-supplied'; "$name=$($PlayerSupplied[$name])" })
  $preference = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'   # Windows PowerShell 5 makes an error record of each stderr line
  try { $output = & (Get-RecompPython) -B (Join-Path $PSScriptRoot '../recomp_closure.py') $stage @list 2>&1 }
  finally { $ErrorActionPreference = $preference }
  $text = (@($output) | ForEach-Object { "$_" }) -join "`n"
  if ($LASTEXITCODE -ne 0) { throw $text }
  return $text
}
