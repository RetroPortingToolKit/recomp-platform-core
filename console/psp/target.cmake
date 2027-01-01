if(NOT CMAKE_CROSSCOMPILING OR NOT (PSP))
    message(FATAL_ERROR "Use the PSP SDK toolchain")
endif()
target_include_directories(${core} PRIVATE "${CMAKE_CURRENT_LIST_DIR}")

function(recomp_psp_package runner title)
    create_pbp_file(TARGET "${runner}" TITLE "${title}" ${ARGN})
endfunction()
