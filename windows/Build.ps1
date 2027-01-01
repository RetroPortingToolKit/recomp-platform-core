# Native argv for Windows PowerShell 5.1 hosts without Python. The engine owns
# process execution, working directory, profiles, custom definitions and hooks.
. (Join-Path $PSScriptRoot 'Toolchain.ps1')

function Assert-RecompBuildCache {
    param([string]$Build, [hashtable]$Requested)
    $cache = Join-Path $Build 'CMakeCache.txt'
    if (!(Test-Path -LiteralPath $cache -PathType Leaf)) { return }
    foreach ($line in Get-Content -LiteralPath $cache -Encoding UTF8) {
        if ($line -cnotmatch '^CMAKE_(\w+):[^=]*=(.*)$') { continue }
        $key, $old = $Matches[1], $Matches[2]
        if ($old.EndsWith("-NOTFOUND") -or !$Requested.ContainsKey($key)) { continue }
        $new = $Requested[$key]
        if ($new -ceq $old) { continue }
        if ($key -match '^(C|CXX|ASM|RC|CUDA)_COMPILER$|^MAKE_PROGRAM$' -and
            $new -and ![IO.Path]::IsPathRooted($new)) {
            $new = Resolve-RecompExecutable -Name $new
        }
        if ($new -and $old -and [IO.Path]::IsPathRooted($new) -and [IO.Path]::IsPathRooted($old)) {
            if ([IO.Path]::GetFullPath($new) -eq [IO.Path]::GetFullPath($old)) { continue }
            if ((Test-Path -LiteralPath $old) -and (Test-Path -LiteralPath $new) -and
                (Get-RecompPhysicalPath $old) -eq (Get-RecompPhysicalPath $new)) { continue }
        }
        throw "CMAKE_$key differs from $cache. Use a separate build directory for this configuration."
    }
}

# Omit Source for build-only use. Presets remain CMake's responsibility. Pass
# any selected compiler, generator or SDK overrides explicitly in ConfigureArgs
# so they participate in the cache check. Do not pass -S or -B a second time.
function Get-RecompBuildPlan {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$Build,
        [string]$Source, [string]$Generator, [string]$Preset,
        [string[]]$ConfigureArgs = @(), [switch]$ConfigureOnly,
        [int]$Jobs, [string]$Configuration, [string[]]$Targets = @()
    )
    if (!$ConfigureOnly -and $Jobs -lt 1) { throw 'Build jobs must be positive.' }
    if (!$Source -and ($ConfigureOnly -or $Preset -or $Generator -or $ConfigureArgs)) {
        throw 'Supply Source to configure a build.'
    }
    $directory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Build)
    $requested = @{ CACHEFILE_DIR = $directory }
    $configure = @()
    if ($Source) {
        $requested.HOME_DIRECTORY = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Source)
        if ($Preset) { $configure += @('--preset', $Preset) }
        $configure += @('-S', $Source, '-B', $Build)
        if ($Generator) {
            $configure += @('-G', $Generator)
            $requested.GENERATOR = $Generator
        }
        $options = @{ G = 'GENERATOR'; A = 'GENERATOR_PLATFORM'; T = 'GENERATOR_TOOLSET' }
        for ($i = 0; $i -lt $ConfigureArgs.Count; ++$i) {
            $arg = $ConfigureArgs[$i]
            if ($arg -cmatch '^-[SB]|^--(preset|fresh|build)(=|$)') {
                throw "Unexpected configure override: $arg"
            }
            if ($arg -cin @('-G','-A','-T','-D','--toolchain')) {
                if (++$i -ge $ConfigureArgs.Count) { throw "Missing value for $arg" }
                if ($arg -ceq '--toolchain') { $arg += '=' }
                $arg += $ConfigureArgs[$i]
            }
            if ($arg -cmatch '^-([GAT])(.+)$') {
                if ($Matches[1] -eq 'G' -and $requested.ContainsKey('GENERATOR')) { throw 'Specify the generator once.' }
                $requested[$options[$Matches[1]]] = $Matches[2]
            } elseif ($arg -cmatch '^--toolchain=(.*)$') {
                $requested.TOOLCHAIN_FILE = $Matches[1]
            } elseif ($arg -cmatch '^-DCMAKE_(\w+)(?::[^=]*)?=(.*)$') {
                $key, $value = $Matches[1], $Matches[2]
                if ($key -cmatch '^((C|CXX|ASM|RC|CUDA)_COMPILER(_TARGET)?|MAKE_PROGRAM|TOOLCHAIN_FILE|GENERATOR(_INSTANCE|_PLATFORM|_TOOLSET)?|SYSTEM_NAME|SYSTEM_PROCESSOR|SYSROOT(_LINK|_COMPILE)?|CUDA_HOST_COMPILER|OSX_ARCHITECTURES|OSX_SYSROOT|ANDROID_(ARCH_ABI|NDK)|VS_WINDOWS_TARGET_PLATFORM_VERSION)$') {
                    $requested[$key] = $value
                }
            }
        }
        foreach ($key in 'TOOLCHAIN_FILE','GENERATOR','GENERATOR_PLATFORM','GENERATOR_TOOLSET') {
            $value = [Environment]::GetEnvironmentVariable("CMAKE_$key")
            if ($value -and !$requested.ContainsKey($key)) { $requested[$key] = $value }
        }
        # CMake ignores changes to CC/CXX after initial configuration.
        if (!$requested['TOOLCHAIN_FILE']) {
            foreach ($language in 'C','CXX') {
                $key = $language + '_COMPILER'
                $value = if ($language -eq 'C') { $env:CC } else { $env:CXX }
                if ($value -and !$requested.ContainsKey($key) -and
                    ($value -notmatch '\s' -or (Test-Path -LiteralPath $value -PathType Leaf))) {
                    $requested[$key] = $value
                }
            }
        }
        $configure += $ConfigureArgs
    }
    Assert-RecompBuildCache -Build $directory -Requested $requested
    $compile = @()
    if (!$ConfigureOnly) {
        $compile = @('--build', $Build)
        if ($Configuration) { $compile += @('--config', $Configuration) }
        if ($Targets) { $compile += '--target'; $compile += $Targets }
        $compile += @('--parallel', [string]$Jobs)
    }
    [pscustomobject]@{ Configure = [string[]]$configure; Build = [string[]]$compile }
}
