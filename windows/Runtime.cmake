# Accept literal SDK DLL paths, imported targets and generated runtime lists.
include_guard(GLOBAL)

function(recomp_runtime_copy_command out_var destination)
    string(REPLACE ";" "$<SEMICOLON>" _files "${ARGN}")
    set(_command COMMAND "${CMAKE_COMMAND}"
        "-DRECOMP_DESTINATION=${destination}"
        "-DRECOMP_FILES=$<JOIN:${_files},|>"
        -P "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/CopyRuntime.cmake")
    set(${out_var} "${_command}" PARENT_SCOPE)
endfunction()

function(recomp_copy_runtime_files target)
    recomp_runtime_copy_command(_copy "$<TARGET_FILE_DIR:${target}>" ${ARGN})
    add_custom_command(TARGET ${target} POST_BUILD ${_copy} VERBATIM)
endfunction()
