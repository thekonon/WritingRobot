# PC tests of the firmware logic that has no hardware dependency.
# Uses the Unity framework from 3_TCurveLib and a fake HAL header (fakes/).
#
#   cmake -S . -B build -G "MinGW Makefiles"
#   cmake --build build
#   ctest --test-dir build --output-on-failure      (or run build/motion_tests etc.)

cmake_minimum_required(VERSION 3.10)
project(FirmwareTests LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(FIRMWARE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/..)
set(SETTINGS_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../../0_Settings)
set(UNITY_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../../3_TCurveLib/Unity/src)

enable_testing()

function(firmware_test name)
    add_executable(${name} ${ARGN} ${UNITY_DIR}/unity.c)
    # fakes/ first, so "stm32f1xx_hal.h" is the fake, not the real HAL
    target_include_directories(${name} PRIVATE fakes ${FIRMWARE_DIR}/Core/Inc ${SETTINGS_DIR} ${UNITY_DIR})
    target_compile_options(${name} PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-Wall -Wextra>)
    target_compile_definitions(${name} PRIVATE UNITY_INCLUDE_DOUBLE)   # TEST_ASSERT_DOUBLE_*
    add_test(NAME ${name} COMMAND ${name})
endfunction()

# Shortest way across 0 (motion_wrap) and the A4988 class
firmware_test(motion_tests
    test_motion.cpp
    ${FIRMWARE_DIR}/Core/Src/motion_wrap.cpp
    ${FIRMWARE_DIR}/Core/Src/a4988.cpp
)

# Look-ahead planner and step generator: constant acceleration, max velocity, corners
firmware_test(planner_tests
    test_planner.cpp
    ${FIRMWARE_DIR}/Core/Src/motion_planner.cpp
    ${FIRMWARE_DIR}/Core/Src/step_generator.cpp
    ${FIRMWARE_DIR}/Core/Src/motion_wrap.cpp
    ${FIRMWARE_DIR}/Core/Src/a4988.cpp
)

# Set_motors queue and Status_queue (flow control)
firmware_test(comm_tests
    test_comm.cpp
    ${FIRMWARE_DIR}/Core/Src/robot_comm.cpp
    ${FIRMWARE_DIR}/Core/Src/can_protocol.cpp
)

# Wire formats: CAN payloads, stream frames, a whole UART/RTT link (pinned to the app's bytes)
firmware_test(protocol_tests
    test_protocol.cpp
    ${FIRMWARE_DIR}/Core/Src/robot_comm.cpp
    ${FIRMWARE_DIR}/Core/Src/can_protocol.cpp
    ${FIRMWARE_DIR}/Core/Src/stream_frame.cpp
    ${FIRMWARE_DIR}/Core/Src/stream_comm.cpp
)
