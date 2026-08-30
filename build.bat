@echo off
setlocal
cd /d "%~dp0"

rem Original MSYS2 MinGW64 path (same as the original VS Code task)
set "GPP=C:\msys64\mingw64\bin\g++.exe"
if not exist "%GPP%" (
    where g++ >nul 2>&1
    if errorlevel 1 (
        echo g++ was not found.
        echo Expected: C:\msys64\mingw64\bin\g++.exe
        echo Install MSYS2 (https://www.msys2.org/) or add g++ to PATH.
        echo Or build with CMake:
        echo   cmake -B build -G "MinGW Makefiles"
        echo   cmake --build build
        exit /b 1
    )
    set "GPP=g++"
)

echo Building Main2.exe with %GPP%
"%GPP%" -std=c++17 -Wall -o Main2.exe Main.cpp
exit /b %errorlevel%
