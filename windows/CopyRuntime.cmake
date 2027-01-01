# A generator expression can expand to no DLLs (e.g. a static build).
if(NOT RECOMP_FILES)
    return()
endif()
string(REPLACE "|" ";" _files "${RECOMP_FILES}")
file(MAKE_DIRECTORY "${RECOMP_DESTINATION}")
execute_process(COMMAND "${CMAKE_COMMAND}" -E copy_if_different ${_files} "${RECOMP_DESTINATION}"
                RESULT_VARIABLE _status)
if(NOT _status EQUAL 0)
    message(FATAL_ERROR "Failed to stage runtime files for ${RECOMP_DESTINATION}")
endif()
