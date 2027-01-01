# Script entry point for post-build and cross-build staging.
cmake_minimum_required(VERSION 3.19)
include("${CMAKE_CURRENT_LIST_DIR}/PeRuntime.cmake")
get_filename_component(_stage "${RECOMP_RUNTIME_EXE}" ABSOLUTE)
get_filename_component(_stage "${_stage}" DIRECTORY)
if(RECOMP_RUNTIME_LIBRARY)
    set(_seed "${RECOMP_RUNTIME_LIBRARY}")
else()
    set(_seed "${RECOMP_RUNTIME_EXE}")
endif()
recomp_stage_pe(_resolved "${_stage}" "${RECOMP_RUNTIME_OBJDUMP}"
    SEEDS "${_seed}" ${RECOMP_RUNTIME_EXTRA}
    DIRECTORIES "${_stage}" ${RECOMP_RUNTIME_BIN} ${RECOMP_RUNTIME_SEARCH_DIRS})
