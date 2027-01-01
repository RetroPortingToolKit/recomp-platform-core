# Compatibility entry point for existing Windows consumers.
if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot '../toolchains/Toolchain.ps1'))) {
    throw 'Initialize recomp-toolchain-core with git submodule update --init --recursive'
}
. (Join-Path $PSScriptRoot '../toolchains/Toolchain.ps1')
