# Caller supplies candidates in priority order. Return an empty string when
# no single prefix supplies the requested tools, allowing an engine fallback.
function Find-RecompMinGW {
    param([string[]]$Candidates, [switch]$COnly)
    $tools = @('gcc.exe', 'ninja.exe')
    if (!$COnly) { $tools += 'g++.exe' }
    foreach ($directory in $Candidates) {
        if (!$directory) { continue }
        $missing = @($tools | Where-Object {
            !(Test-Path -LiteralPath (Join-Path $directory $_) -PathType Leaf)
        })
        if (!$missing.Count) { return $directory }
    }
    return ''
}

function Get-RecompCompilerArgs {
    param([Parameter(Mandatory)][string]$BinDir, [switch]$COnly)
    if (!(Find-RecompMinGW -Candidates $BinDir -COnly:$COnly)) {
        throw "Incomplete MinGW toolchain in $BinDir"
    }
    $bin = $BinDir.TrimEnd('\','/').Replace('\','/')
    "-DCMAKE_C_COMPILER=$bin/gcc.exe"
    if (!$COnly) { "-DCMAKE_CXX_COMPILER=$bin/g++.exe" }
    "-DCMAKE_MAKE_PROGRAM=$bin/ninja.exe"
}
