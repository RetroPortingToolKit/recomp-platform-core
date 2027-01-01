include("${CMAKE_CURRENT_LIST_DIR}/PeRuntime.cmake")

# Prefer build outputs over SDK files and require a self-contained x64 result.
function(recomp_stage_mingw_x64 BUILD EXE STAGE bin_dir out_names)
    file(MAKE_DIRECTORY "${STAGE}")
    execute_process(COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${BUILD}/${EXE}" "${STAGE}"
                    COMMAND_ERROR_IS_FATAL ANY)
    recomp_stage_pe(_runtime "${STAGE}" "${bin_dir}/objdump.exe"
        MACHINE x64 SEEDS "${STAGE}/${EXE}" DIRECTORIES "${BUILD}" "${bin_dir}")
    set(${out_names} "${_runtime}" PARENT_SCOPE)
endfunction()
