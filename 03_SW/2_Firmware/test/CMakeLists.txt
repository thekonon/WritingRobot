# PC tests of the firmware logic that has no hardware dependency.
# Uses the Unity framework from 3_TCurveLib and a fake HAL header (fakes/).
#
#   cmake -S . -B build -G "MinGW Makefiles"
#   cmake --build build
#   ctest --test-dir build --output-on-failure      (or run build/motion_tests)

cmake_minimum_required(VERSION 3.10)
project(FirmwareTests LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(FIRMWARE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(UNITY_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../../3_TCurveLib/Unity/src)

add_executable(motion_tests
    test_motion.cpp
    ${FIRMWARE_DIR}/Core/Src/motion_wrap.cpp
    ${FIRMWARE_DIR}/Core/Src/a4988.cpp
    ${UNITY_DIR}/unity.c
)
# fakes/ first, so "stm32f1xx_hal.h" is the fake, not the real HAL
target_include_directories(motion_tests PRIVATE fakes ${FIRMWARE_DIR}/Core/Inc ${UNITY_DIR})
target_compile_options(motion_tests PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-Wall -Wextra>)

enable_testing()
add_test(NAME motion COMMAND motion_tests)
