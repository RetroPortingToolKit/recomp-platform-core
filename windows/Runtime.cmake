# Accept literal SDK DLL paths, imported targets and generated runtime lists.
include_guard(GLOBAL)
set_property(GLOBAL PROPERTY RECOMP_WINDOWS_COPY_SCRIPT "${CMAKE_CURRENT_LIST_DIR}/CopyRuntime.cmake")

function(recomp_runtime_copy_command out_var destination)
    get_property(_script GLOBAL PROPERTY RECOMP_WINDOWS_COPY_SCRIPT)
    string(REPLACE ";" "$<SEMICOLON>" _files "${ARGN}")
    set(_command COMMAND "${CMAKE_COMMAND}"
        "-DRECOMP_DESTINATION=${destination}"
        "-DRECOMP_FILES=$<JOIN:${_files},|>"
        -P "${_script}")
    set(${out_var} "${_command}" PARENT_SCOPE)
endfunction()

function(recomp_copy_runtime_files target)
    recomp_runtime_copy_command(_copy "$<TARGET_FILE_DIR:${target}>" ${ARGN})
    add_custom_command(TARGET ${target} POST_BUILD ${_copy} VERBATIM)
endfunction()

# Use CMake's native install-time resolver for targets with a RUNTIME_DEPENDENCY_SET.
function(recomp_install_runtime_set dependency_set component)
    install(RUNTIME_DEPENDENCY_SET "${dependency_set}" DESTINATION . COMPONENT "${component}"
        DIRECTORIES ${ARGN}
        PRE_EXCLUDE_REGEXES "api-ms-.*" "ext-ms-.*"
        POST_EXCLUDE_REGEXES ".*[Ww][Ii][Nn][Dd][Oo][Ww][Ss][/\\\\].*")
endfunction()
