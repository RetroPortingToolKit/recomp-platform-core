# Stage the declared executable and companion libraries plus compiler redistributables.
function Copy-RecompCompilerRuntime {
    param([string]$Bin, [string]$Stage, [string]$Compiler, [string[]]$Files)
    foreach ($file in $Files) {
        if (!$file -or $file -ne [IO.Path]::GetFileName($file) -or $file -in @('.', '..')) {
            throw "Expected a runtime basename: $file"
        }
        Copy-Item -LiteralPath (Join-Path $Bin $file) -Destination $Stage -ErrorAction Stop
    }
    $compilerBin = if ($compiler) { Split-Path -Parent $compiler } else { '' }
    $gnuRuntimes = @('libgcc_s_seh-1.dll','libstdc++-6.dll','libwinpthread-1.dll')
    $gnu = $compilerBin -and (Test-Path -LiteralPath (Join-Path $compilerBin 'libstdc++-6.dll'))
    foreach ($file in 'msvcp140.dll','vcruntime140.dll','vcruntime140_1.dll',
                     'msvcp140_1.dll','msvcp140_2.dll','concrt140.dll','vccorlib140.dll',
                     'msvcp140_atomic_wait.dll','msvcp140_codecvt_ids.dll',
                     'libgcc_s_seh-1.dll','libstdc++-6.dll','libwinpthread-1.dll') {
        $source = Join-Path $bin $file
        if ($gnu -and $file -in $gnuRuntimes -and -not (Test-Path -LiteralPath $source)) {
            $source = Join-Path $compilerBin $file
            if (-not (Test-Path -LiteralPath $source)) { throw "Missing GNU runtime dependency: $file" }
        }
        if (Test-Path -LiteralPath $source) { Copy-Item -LiteralPath $source -Destination $stage -ErrorAction Stop }
    }
}
