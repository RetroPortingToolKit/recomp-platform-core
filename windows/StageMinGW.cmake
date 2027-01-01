function(_recomp_is_system_library path out)
    file(TO_CMAKE_PATH "${path}" normalized)
    file(TO_CMAKE_PATH "$ENV{SystemRoot}/System32" os_root)
    string(TOLOWER "${normalized}" normalized)
    string(TOLOWER "${os_root}" os_root)
    cmake_path(IS_PREFIX os_root "${normalized}" NORMALIZE system)
    set(${out} "${system}" PARENT_SCOPE)
endfunction()

# Check the architecture, reject collisions and re-resolve the final stage in isolation.
function(recomp_stage_mingw_x64 BUILD EXE STAGE bin_dir out_names)
    set(CMAKE_GET_RUNTIME_DEPENDENCIES_PLATFORM windows+pe)
    set(CMAKE_GET_RUNTIME_DEPENDENCIES_TOOL objdump)
    set(CMAKE_GET_RUNTIME_DEPENDENCIES_COMMAND "${bin_dir}/objdump.exe")
    execute_process(COMMAND "${CMAKE_GET_RUNTIME_DEPENDENCIES_COMMAND}" -f "${BUILD}/${EXE}"
                    RESULT_VARIABLE result OUTPUT_VARIABLE architecture)
    if(NOT result EQUAL 0 OR NOT architecture MATCHES "pei-x86-64")
        message(FATAL_ERROR "Game runtime is not a readable x64 PE image")
    endif()
    set(os_excludes "^[Aa][Pp][Ii]-[Mm][Ss]-" "^[Ee][Xx][Tt]-[Mm][Ss]-")
    file(GET_RUNTIME_DEPENDENCIES
        EXECUTABLES "${BUILD}/${EXE}"
        DIRECTORIES "${BUILD}" "${bin_dir}"
        PRE_EXCLUDE_REGEXES ${os_excludes}
        POST_EXCLUDE_REGEXES ".*[Ww][Ii][Nn][Dd][Oo][Ww][Ss]/[Ss][Yy][Ss][Tt][Ee][Mm]32/.*"
        RESOLVED_DEPENDENCIES_VAR resolved UNRESOLVED_DEPENDENCIES_VAR unresolved
        CONFLICTING_DEPENDENCIES_PREFIX conflicts)
    if(unresolved OR conflicts_FILENAMES)
        message(FATAL_ERROR "Incomplete runtime closure: ${unresolved}; conflicting ${conflicts_FILENAMES}")
    endif()
    file(COPY "${BUILD}/${EXE}" DESTINATION "${STAGE}")
    set(runtime_names)
    foreach(dependency IN LISTS resolved)
        _recomp_is_system_library("${dependency}" system)
        if(system)
            continue()
        endif()
        get_filename_component(name "${dependency}" NAME)
        # Require x64 binaries and reject a dependency collision before staging.
        execute_process(COMMAND "${CMAKE_GET_RUNTIME_DEPENDENCIES_COMMAND}" -f "${dependency}"
                        RESULT_VARIABLE result OUTPUT_VARIABLE architecture)
        if(NOT result EQUAL 0 OR NOT architecture MATCHES "pei-x86-64")
            message(FATAL_ERROR "Runtime is not a readable x64 PE image: ${dependency}")
        endif()
        file(COPY "${dependency}" DESTINATION "${STAGE}")
        list(APPEND runtime_names "${name}")
    endforeach()
    set(${out_names} "${runtime_names}" PARENT_SCOPE)
    # Re-scan the actual stage: non-OS imports must resolve to the staged file,
    # independent of any compiler DLLs which happen to be on the developer PATH.
    file(GET_RUNTIME_DEPENDENCIES EXECUTABLES "${STAGE}/${EXE}"
        DIRECTORIES "${STAGE}" PRE_EXCLUDE_REGEXES ${os_excludes}
        POST_EXCLUDE_REGEXES ".*[Ww][Ii][Nn][Dd][Oo][Ww][Ss]/[Ss][Yy][Ss][Tt][Ee][Mm]32/.*"
        RESOLVED_DEPENDENCIES_VAR staged UNRESOLVED_DEPENDENCIES_VAR missing)
    if(missing)
        message(FATAL_ERROR "Staged runtime has missing dependencies: ${missing}")
    endif()
    foreach(dependency IN LISTS staged)
        _recomp_is_system_library("${dependency}" system)
        if(system)
            continue()
        endif()
        file(TO_CMAKE_PATH "${dependency}" dependency)
        get_filename_component(directory "${dependency}" DIRECTORY)
        cmake_path(NORMAL_PATH directory)
        cmake_path(NORMAL_PATH STAGE OUTPUT_VARIABLE stage_path)
        if(NOT directory STREQUAL stage_path)
            message(FATAL_ERROR "Runtime dependency resolves outside stage: ${dependency}")
        endif()
    endforeach()
endfunction()
