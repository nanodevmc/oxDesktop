cmake_minimum_required(VERSION 3.25)
project(oxdesktop_cpp_tests LANGUAGES CXX)

include(CTest)
include(FetchContent)
find_package(Qt6 REQUIRED COMPONENTS Core)
find_package(GTest CONFIG QUIET)
if (NOT GTest_FOUND)
    set(BUILD_GMOCK OFF CACHE BOOL "" FORCE)
    set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
    set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)
    FetchContent_Declare(googletest
        GIT_REPOSITORY https://github.com/google/googletest.git
        GIT_TAG b514bdc898e2951020cbdca1304b75f5950d1f59
        GIT_SHALLOW FALSE
    )
    FetchContent_MakeAvailable(googletest)
endif()

set(ox_source "${CMAKE_CURRENT_LIST_DIR}/../../Telegram/SourceFiles")
add_library(oxdesktop_testable STATIC
    "${ox_source}/oxdesk/oxdesk_icon_pack_validation.cpp"
    "${ox_source}/oxdesk/oxdesk_update_version.cpp"
    "${ox_source}/oxdesk/oxdesk_plugin_qt_types.cpp"
    "${ox_source}/oxdesk/oxdesk_plugin_hash.cpp"
    "${ox_source}/oxdesk/oxdesk_lyrics_parser.cpp"
    "${ox_source}/oxdesk/oxdesk_media_hash.cpp"
)
target_include_directories(oxdesktop_testable PUBLIC "${ox_source}")
target_link_libraries(oxdesktop_testable PUBLIC Qt6::Core)
target_compile_features(oxdesktop_testable PUBLIC cxx_std_20)
if (MSVC)
    target_compile_options(oxdesktop_testable PUBLIC /utf-8)
endif()

set(OX_SANITIZER "none" CACHE STRING "none, address, undefined or thread")
set_property(CACHE OX_SANITIZER PROPERTY STRINGS none address undefined thread)
option(OX_COVERAGE "Instrument own code for LLVM source coverage" OFF)
option(OX_FUZZ "Build the libFuzzer harness" OFF)
if (NOT OX_SANITIZER MATCHES "^(none|address|undefined|thread)$")
    message(FATAL_ERROR "Unknown sanitizer: ${OX_SANITIZER}")
endif()
if (NOT OX_SANITIZER STREQUAL "none" OR OX_COVERAGE OR OX_FUZZ)
    if (NOT CMAKE_CXX_COMPILER_ID MATCHES "^(Clang|GNU)$" OR MSVC)
        message(FATAL_ERROR "Instrumentation requires a GNU-style Clang or GCC toolchain")
    endif()
endif()
if ((OX_COVERAGE OR OX_FUZZ) AND NOT CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
    message(FATAL_ERROR "Coverage and libFuzzer require Clang")
endif()
if (OX_FUZZ AND NOT OX_SANITIZER STREQUAL "none")
    message(FATAL_ERROR "Run the fuzz target separately from sanitizer test builds")
endif()
if (NOT OX_SANITIZER STREQUAL "none")
    target_compile_options(oxdesktop_testable PUBLIC "-fsanitize=${OX_SANITIZER}" -fno-omit-frame-pointer)
    target_link_options(oxdesktop_testable PUBLIC "-fsanitize=${OX_SANITIZER}")
endif()
if (OX_COVERAGE)
    target_compile_options(oxdesktop_testable PUBLIC -fprofile-instr-generate -fcoverage-mapping)
    target_link_options(oxdesktop_testable PUBLIC -fprofile-instr-generate -fcoverage-mapping)
endif()

add_executable(oxdesktop_cpp_tests validation_test.cpp version_test.cpp plugin_types_test.cpp hash_test.cpp lyrics_test.cpp media_hash_test.cpp)
target_link_libraries(oxdesktop_cpp_tests PRIVATE oxdesktop_testable GTest::gtest_main)
find_package(Threads REQUIRED)
target_link_libraries(oxdesktop_cpp_tests PRIVATE Threads::Threads)
include(GoogleTest)
gtest_discover_tests(oxdesktop_cpp_tests DISCOVERY_MODE PRE_TEST)

if (OX_FUZZ)
    target_compile_options(oxdesktop_testable PRIVATE -fsanitize=fuzzer-no-link,address,undefined)
    target_link_options(oxdesktop_testable INTERFACE -fsanitize=address,undefined)
    add_executable(oxdesktop_fuzz validation_fuzz.cpp)
    target_link_libraries(oxdesktop_fuzz PRIVATE oxdesktop_testable)
    target_compile_options(oxdesktop_fuzz PRIVATE -fsanitize=fuzzer,address,undefined)
    target_link_options(oxdesktop_fuzz PRIVATE -fsanitize=fuzzer,address,undefined)
endif()
