FROM gcc:14.2

WORKDIR /app

# Copy all source files
COPY . .

# Compile with the same Makefile used on Linux/macOS (produces ./Main2)
RUN make

# Default command
CMD ["./Main2"]
