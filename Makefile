# EventSat compressor — GNU Make for macOS, Linux, Windows (MSYS2 / MinGW), and Jetson.
#
#   make          → optimized Main2 (-O3); use this for paper timings
#   make debug    → -g, no optimization
#   make jetson   → -O3 -march=native for NVIDIA Jetson (Orin Nano / AGX / Xavier)
#   make clean
#
# Override the compiler if needed:  make CXX=clang++

OPTFLAGS ?= -O3 -DNDEBUG
CXXFLAGS ?= -std=c++17 -Wall $(OPTFLAGS)
SRC      := Main.cpp

# Windows sets OS=Windows_NT in cmd, PowerShell, MSYS, and Git Bash.
ifeq ($(OS),Windows_NT)
    DETECTED_OS := Windows
    EXEEXT      := .exe
    # Original MSYS2 MinGW64 toolchain
    CXX ?= C:/msys64/mingw64/bin/g++.exe
else
    UNAME_S     := $(shell uname -s 2>/dev/null)
    DETECTED_OS := $(if $(UNAME_S),$(UNAME_S),Unix)
    EXEEXT      :=
    ifeq ($(UNAME_S),Darwin)
        CXX ?= /usr/bin/clang++
    else
        CXX ?= /usr/bin/g++
    endif
endif

TARGET := Main2$(EXEEXT)

.PHONY: all debug jetson clean mac linux windows

all: $(TARGET)

debug: OPTFLAGS :=
debug: CXXFLAGS = -std=c++17 -Wall -g
debug: $(TARGET)

# Max-performance CPU build on Jetson. Enable max clocks first:
#   sudo nvpmodel -m 0 && sudo jetson_clocks
jetson: CXXFLAGS = -std=c++17 -Wall -O3 -DNDEBUG -march=native -mtune=native
jetson: $(TARGET)

$(TARGET): $(SRC)
	@echo "Building $(TARGET) for $(DETECTED_OS) with $(CXX)"
	$(CXX) $(CXXFLAGS) -o $@ $(SRC)

# Aliases so older "make mac" / platform-specific habits still work.
mac linux windows: all

clean:
ifeq ($(OS),Windows_NT)
	-cmd /C "del /Q Main2.exe Main.exe Main2 2>nul"
	-rm -f Main2.exe Main.exe Main2
else
	rm -f Main2 Main2.exe Main.exe
endif
