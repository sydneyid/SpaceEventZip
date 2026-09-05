cmake_minimum_required(VERSION 3.10)
project(EventSat LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(Main2 Main.cpp)
target_include_directories(Main2 PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")

# Match `make`: put Main2 / Main2.exe in the project root so scripts find it.
set_target_properties(Main2 PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_DEBUG "${CMAKE_CURRENT_SOURCE_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_CURRENT_SOURCE_DIR}"
)

if(MSVC)
    target_compile_options(Main2 PRIVATE /W3)
else()
    target_compile_options(Main2 PRIVATE -Wall)
    target_compile_options(Main2 PRIVATE $<$<CONFIG:Release>:-O3 -DNDEBUG>)
endif()
