# Add the NACP and NRO targets to the engine's existing executable.
function(recomp_switch_nro target title author version)
    set(meta "${CMAKE_CURRENT_BINARY_DIR}/${target}.nacp")
    nx_generate_nacp(OUTPUT "${meta}" NAME "${title}" AUTHOR "${author}" VERSION "${version}")
    nx_create_nro(${target} NACP "${meta}" ${ARGN})
endfunction()
