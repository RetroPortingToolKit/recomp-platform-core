if(NOT CMAKE_CROSSCOMPILING OR NOT (CMAKE_C_COMPILER MATCHES "ppu-gcc"))
    message(FATAL_ERROR "Use the PS3 SDK toolchain")
endif()
target_include_directories(${core} PRIVATE "${CMAKE_CURRENT_LIST_DIR}")

target_link_libraries(${core} PUBLIC sysutil io)
function(recomp_ps3_package runner)
    find_program(RECOMP_MAKE_SELF make_self HINTS "$ENV{PS3DEV}/bin" REQUIRED)
    add_custom_command(OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/${runner}.self"
        COMMAND "${RECOMP_MAKE_SELF}" "$<TARGET_FILE:${runner}>"
                "${CMAKE_CURRENT_BINARY_DIR}/${runner}.self"
        DEPENDS "${runner}" VERBATIM)
    add_custom_target("${runner}_self" ALL DEPENDS "${CMAKE_CURRENT_BINARY_DIR}/${runner}.self")
endfunction()
