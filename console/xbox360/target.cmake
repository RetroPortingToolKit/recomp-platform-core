if(NOT CMAKE_CROSSCOMPILING OR NOT (CMAKE_C_COMPILER MATCHES "xenon-gcc"))
    message(FATAL_ERROR "Use the Xbox 360 SDK toolchain")
endif()
target_include_directories(${core} PRIVATE "${CMAKE_CURRENT_LIST_DIR}")

target_link_libraries(${core} PUBLIC xenon m fat)
function(recomp_xbox360_package runner)
    find_program(RECOMP_XENON_COPY xenon-objcopy HINTS "$ENV{DEVKITXENON}/bin" REQUIRED)
    if(NOT EXISTS "$ENV{DEVKITXENON}/app.lds")
        message(FATAL_ERROR "Set DEVKITXENON to the SDK with app.lds")
    endif()
    target_link_options(${runner} PRIVATE -n "-T$ENV{DEVKITXENON}/app.lds")
    add_custom_command(OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/xenon.elf"
        COMMAND "${RECOMP_XENON_COPY}" -O elf32-powerpc --adjust-vma 0x80000000
                "$<TARGET_FILE:${runner}>" "${CMAKE_CURRENT_BINARY_DIR}/xenon.elf"
        DEPENDS "${runner}" VERBATIM)
    add_custom_target("${runner}_xell" ALL DEPENDS "${CMAKE_CURRENT_BINARY_DIR}/xenon.elf")
endfunction()
