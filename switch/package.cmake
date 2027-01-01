# Add the NACP and NRO targets to the engine's existing executable.
function(recomp_switch_nro target title author version)
    set(meta "${CMAKE_CURRENT_BINARY_DIR}/${target}.nacp")
    nx_generate_nacp(OUTPUT "${meta}" NAME "${title}" AUTHOR "${author}" VERSION "${version}")
    nx_create_nro(${target} NACP "${meta}" ${ARGN})
endfunction()

# Opt in only for the SDL2/OpenGL recomp-ui target. Keep the actual ImGui
# backend untouched so the adapter can delegate non-touch input normally.
function(recomp_switch_launcher_touch target ui_root)
    target_sources(${target} PRIVATE "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/launcher_touch.cpp")
    set_property(SOURCE "${ui_root}/src/common/backends/imgui/launcher_imgui.cpp"
        TARGET_DIRECTORY ${target} APPEND PROPERTY COMPILE_DEFINITIONS
        ImGui_ImplSDL2_InitForOpenGL=RecompSwitchUIInit
        ImGui_ImplSDL2_ProcessEvent=RecompSwitchUIEvent)
endfunction()
