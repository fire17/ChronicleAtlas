cmake_minimum_required(VERSION 3.22)
project(ChronicleDiarizer LANGUAGES C CXX)
if(NOT ANDROID OR NOT IS_DIRECTORY "${NEMO_SOURCE}/src/asr/diar")
    message(FATAL_ERROR "Configure with the Android NDK and a verified NEMO_SOURCE")
endif()
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_CXX_VISIBILITY_PRESET hidden)
set(CMAKE_VISIBILITY_INLINES_HIDDEN ON)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(LLAMA "${NEMO_SOURCE}/llama.cpp")
set(ASR "${NEMO_SOURCE}/src/asr")
set(RUNTIME "${NEMO_SOURCE}/src/runtime/ggml")

# No host ISA detection, dynamic backends, OpenMP runtime or nonbaseline x86 extensions.
foreach(option NATIVE OPENMP CPU_KLEIDIAI BACKEND_DL LLAMAFILE AVX AVX2 BMI2 FMA F16C
               CUDA VULKAN METAL BLAS ACCELERATE BUILD_TESTS BUILD_EXAMPLES ALL_WARNINGS)
    set(GGML_${option} OFF CACHE BOOL "" FORCE)
endforeach()
add_subdirectory("${LLAMA}/ggml" "${CMAKE_BINARY_DIR}/ggml" EXCLUDE_FROM_ALL)

# Compile only the streaming diarizer, mel features and their CPU graph dependencies.
# Link one shared object. No decoder, text generation, HTTP, audio device or model files.
add_library(chronicle_nemo SHARED
    bridge.cpp
    "${ASR}/diar/aosc_state.cpp"
    "${ASR}/diar/diar_pipeline.cpp"
    "${ASR}/diar/sortformer_model.cpp"
    "${ASR}/encoder/fastconformer.cpp"
    "${ASR}/encoder/rel_pos_attention.cpp"
    "${ASR}/encoder/rope_transformer.cpp"
    "${ASR}/encoder/transformer_encoder.cpp"
    "${ASR}/features/fe.cpp"
    "${RUNTIME}/backend.cpp"
    "${RUNTIME}/llama_log_shim.cpp"
    "${RUNTIME}/loader.cpp"
    "${RUNTIME}/logging.cpp"
    "${RUNTIME}/nn.cpp"
    "${RUNTIME}/session.cpp"
    "${RUNTIME}/tensor_container.cpp"
    "${LLAMA}/src/llama-mmap.cpp"
)
target_include_directories(chronicle_nemo PRIVATE
    "${ASR}" "${ASR}/features" "${ASR}/diar" "${ASR}/encoder"
    "${NEMO_SOURCE}/src/common" "${RUNTIME}" "${LLAMA}/src" "${LLAMA}/include")
target_compile_definitions(chronicle_nemo PRIVATE NEMO_SPEECH_GGML_PATCHED=1)
target_link_libraries(chronicle_nemo PRIVATE ggml ggml-base ggml-cpu log android)
target_link_options(chronicle_nemo PRIVATE
    "-Wl,-z,max-page-size=16384" "-Wl,--gc-sections" "-Wl,--exclude-libs,ALL" "-Wl,--no-undefined")
