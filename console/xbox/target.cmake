if(NOT CMAKE_CROSSCOMPILING OR NOT (NXDK))
    message(FATAL_ERROR "Use the Original Xbox SDK toolchain")
endif()
target_include_directories(${core} PRIVATE "${CMAKE_CURRENT_LIST_DIR}")

function(recomp_xbox_package runner title)
    find_program(RECOMP_CXBE cxbe HINTS "$ENV{NXDK_DIR}/tools/cxbe" REQUIRED)
    add_custom_command(OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/default.xbe"
        COMMAND "${RECOMP_CXBE}" "-OUT:${CMAKE_CURRENT_BINARY_DIR}/default.xbe"
                "-TITLE:${title}" "$<TARGET_FILE:${runner}>"
        DEPENDS "${runner}" VERBATIM)
    add_custom_target("${runner}_xbe" ALL DEPENDS "${CMAKE_CURRENT_BINARY_DIR}/default.xbe")
endfunction()
