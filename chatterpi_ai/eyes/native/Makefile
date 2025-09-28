# Makefile for DMA SPI driver
# Supports both standalone compilation and Python extension building

# Compiler and flags
CC = gcc
PYTHON = python3
CFLAGS = -std=c11 -O3 -Wall -Wextra -fPIC -D_GNU_SOURCE
LDFLAGS = -lpthread

# Platform detection
UNAME_S := $(shell uname -s)
UNAME_M := $(shell uname -m)

# Check if running on Raspberry Pi
RASPBERRYPI := $(shell grep -q BCM /proc/cpuinfo 2>/dev/null && echo 1 || echo 0)

# ARM-specific optimizations
ifneq (,$(findstring arm,$(UNAME_M)))
    CFLAGS += -march=native -mtune=native -mfpu=neon-vfpv4 -D__ARM_NEON__
endif

ifneq (,$(findstring aarch64,$(UNAME_M)))
    CFLAGS += -march=native -mcpu=native -D__ARM_NEON__
endif

# Raspberry Pi specific settings
ifeq ($(RASPBERRYPI),1)
    CFLAGS += -DRASPBERRY_PI -DBCM2835
    ifneq (,$(wildcard /opt/vc/include))
        CFLAGS += -I/opt/vc/include
        LDFLAGS += -L/opt/vc/lib -lbcm_host
    endif
endif

# Debug build
ifdef DEBUG
    CFLAGS += -g3 -O0 -DDEBUG -fsanitize=address -fsanitize=undefined
    LDFLAGS += -fsanitize=address -fsanitize=undefined
endif

# Python extension
PYTHON_CFLAGS = $(shell $(PYTHON)-config --cflags)
PYTHON_LDFLAGS = $(shell $(PYTHON)-config --ldflags --embed 2>/dev/null || $(PYTHON)-config --ldflags)

# Source files
SOURCES = dma_spi.c
OBJECTS = $(SOURCES:.c=.o)
HEADERS = dma_spi.h

# Targets
LIBRARY = libdma_spi.so
STATIC_LIB = libdma_spi.a
PYTHON_EXT = dma_spi$(shell $(PYTHON)-config --extension-suffix)
TEST_PROG = test_dma_spi
EXAMPLE_PROG = example_stereo_display

# Default target
all: $(LIBRARY) $(STATIC_LIB) python

# Shared library
$(LIBRARY): $(OBJECTS)
	$(CC) -shared -o $@ $^ $(LDFLAGS)

# Static library
$(STATIC_LIB): $(OBJECTS)
	ar rcs $@ $^

# Object files
%.o: %.c $(HEADERS)
	$(CC) $(CFLAGS) -c -o $@ $<

# Python extension module
python: setup.py $(SOURCES) $(HEADERS)
	$(PYTHON) setup.py build_ext --inplace

# Install Python module
install-python: python
	$(PYTHON) setup.py install

# Test program
$(TEST_PROG): test_dma_spi.c $(LIBRARY)
	$(CC) $(CFLAGS) -o $@ test_dma_spi.c -L. -ldma_spi $(LDFLAGS) -Wl,-rpath,.

# Example program
$(EXAMPLE_PROG): example_stereo_display.c $(LIBRARY)
	$(CC) $(CFLAGS) -o $@ example_stereo_display.c -L. -ldma_spi $(LDFLAGS) -Wl,-rpath,.

# Create test source file
test_dma_spi.c:
	@echo "Creating test program..."
	@cat > test_dma_spi.c << 'EOF'
	#include <stdio.h>
	#include <stdlib.h>
	#include <string.h>
	#include <unistd.h>
	#include <time.h>
	#include "dma_spi.h"

	// Test pattern generation
	void generate_test_pattern(uint16_t *buffer, int width, int height, int frame) {
	    for (int y = 0; y < height; y++) {
	        for (int x = 0; x < width; x++) {
	            // Create animated color bars
	            int offset = (frame * 4) % width;
	            int bar = ((x + offset) * 8 / width) % 8;
	            uint16_t color = 0;

	            switch (bar) {
	                case 0: color = 0xF800; break; // Red
	                case 1: color = 0x07E0; break; // Green
	                case 2: color = 0x001F; break; // Blue
	                case 3: color = 0xFFE0; break; // Yellow
	                case 4: color = 0xF81F; break; // Magenta
	                case 5: color = 0x07FF; break; // Cyan
	                case 6: color = 0xFFFF; break; // White
	                case 7: color = 0x0000; break; // Black
	            }

	            buffer[y * width + x] = color;
	        }
	    }
	}

	int main(int argc, char *argv[]) {
	    printf("DMA SPI Driver Test Program\n");
	    printf("==========================\n\n");

	    // Check DMA availability
	    if (!dma_spi_is_dma_available()) {
	        printf("Warning: DMA not available, using CPU transfers\n");
	    }

	    printf("Driver version: %s\n", dma_spi_get_version());
	    printf("Max SPI speed: %u Hz\n\n", dma_spi_get_max_speed());

	    // Initialize displays
	    printf("Initializing display 0 (OLED)...\n");
	    if (dma_spi_init_display(0, DISPLAY_OLED_SSD1351, 10000000) < 0) {
	        fprintf(stderr, "Failed to initialize display 0\n");
	        return 1;
	    }

	    printf("Initializing display 1 (OLED)...\n");
	    if (dma_spi_init_display(1, DISPLAY_OLED_SSD1351, 10000000) < 0) {
	        fprintf(stderr, "Failed to initialize display 1\n");
	        dma_spi_cleanup();
	        return 1;
	    }

	    // Allocate frame buffers
	    uint16_t *left_buffer = malloc(128 * 128 * sizeof(uint16_t));
	    uint16_t *right_buffer = malloc(128 * 128 * sizeof(uint16_t));

	    if (!left_buffer || !right_buffer) {
	        fprintf(stderr, "Failed to allocate buffers\n");
	        dma_spi_cleanup();
	        return 1;
	    }

	    printf("\nRunning animation test (press Ctrl+C to stop)...\n");

	    // Animation loop
	    int frame = 0;
	    time_t start_time = time(NULL);
	    int total_frames = 0;

	    while (1) {
	        // Generate test patterns
	        generate_test_pattern(left_buffer, 128, 128, frame);
	        generate_test_pattern(right_buffer, 128, 128, frame + 16);

	        // Send to both displays
	        if (dma_spi_send_stereo_frame(left_buffer, right_buffer, true) < 0) {
	            fprintf(stderr, "Transfer failed\n");
	            break;
	        }

	        // Wait for completion
	        dma_spi_wait_vsync_stereo();

	        frame++;
	        total_frames++;

	        // Print statistics every second
	        time_t current_time = time(NULL);
	        if (current_time != start_time) {
	            dma_spi_stats_t stats0, stats1;
	            dma_spi_get_stats(0, &stats0);
	            dma_spi_get_stats(1, &stats1);

	            printf("\rFPS: %.1f | Display 0: %lu frames, %lu bytes | Display 1: %lu frames, %lu bytes",
	                   dma_spi_get_fps(0), stats0.frames_sent, stats0.bytes_sent,
	                   stats1.frames_sent, stats1.bytes_sent);
	            fflush(stdout);

	            start_time = current_time;
	        }

	        // Small delay for animation
	        usleep(16667); // ~60 FPS
	    }

	    // Cleanup
	    free(left_buffer);
	    free(right_buffer);
	    dma_spi_cleanup();

	    return 0;
	}
	EOF

# Create example source file
example_stereo_display.c:
	@echo "Creating example program..."
	@cat > example_stereo_display.c << 'EOF'
	#include <stdio.h>
	#include <stdlib.h>
	#include <string.h>
	#include <unistd.h>
	#include <signal.h>
	#include <math.h>
	#include "dma_spi.h"

	static volatile int running = 1;

	void signal_handler(int sig) {
	    running = 0;
	}

	// Draw a moving circle
	void draw_circle(uint16_t *buffer, int width, int height, int cx, int cy, int radius, uint16_t color) {
	    for (int y = 0; y < height; y++) {
	        for (int x = 0; x < width; x++) {
	            int dx = x - cx;
	            int dy = y - cy;
	            if (dx*dx + dy*dy <= radius*radius) {
	                buffer[y * width + x] = color;
	            } else {
	                buffer[y * width + x] = 0x0000; // Black background
	            }
	        }
	    }
	}

	int main(int argc, char *argv[]) {
	    signal(SIGINT, signal_handler);

	    printf("Stereo Display Example\n");
	    printf("======================\n\n");

	    // Parse command line arguments
	    display_type_t display_type = DISPLAY_OLED_SSD1351;
	    int width = 128, height = 128;

	    for (int i = 1; i < argc; i++) {
	        if (strcmp(argv[i], "-ips") == 0) {
	            display_type = DISPLAY_IPS_ST7789;
	            width = height = 240;
	        } else if (strcmp(argv[i], "-tft") == 0) {
	            display_type = DISPLAY_TFT_ST7735;
	        }
	    }

	    // Initialize both displays
	    printf("Initializing dual displays...\n");
	    if (dma_spi_init_display(0, display_type, 0) < 0 ||
	        dma_spi_init_display(1, display_type, 0) < 0) {
	        fprintf(stderr, "Failed to initialize displays\n");
	        return 1;
	    }

	    // Allocate buffers
	    uint16_t *left = malloc(width * height * sizeof(uint16_t));
	    uint16_t *right = malloc(width * height * sizeof(uint16_t));

	    if (!left || !right) {
	        fprintf(stderr, "Failed to allocate buffers\n");
	        dma_spi_cleanup();
	        return 1;
	    }

	    printf("Running stereo animation (Ctrl+C to exit)...\n");

	    float angle = 0;
	    int radius = width / 6;

	    while (running) {
	        // Calculate circle positions
	        int cx_left = width/2 + (int)(cos(angle) * width/4);
	        int cy_left = height/2 + (int)(sin(angle) * height/4);
	        int cx_right = width/2 + (int)(cos(angle + M_PI/4) * width/4);
	        int cy_right = height/2 + (int)(sin(angle + M_PI/4) * height/4);

	        // Draw circles
	        draw_circle(left, width, height, cx_left, cy_left, radius, 0xF800); // Red
	        draw_circle(right, width, height, cx_right, cy_right, radius, 0x07E0); // Green

	        // Send frames
	        dma_spi_send_stereo_frame(left, right, true);
	        dma_spi_wait_vsync_stereo();

	        angle += 0.05;
	        if (angle > 2 * M_PI) angle -= 2 * M_PI;

	        usleep(16667); // ~60 FPS
	    }

	    printf("\nCleaning up...\n");
	    free(left);
	    free(right);
	    dma_spi_cleanup();

	    return 0;
	}
	EOF

# Install library
install: $(LIBRARY) $(STATIC_LIB) $(HEADERS)
	install -d $(DESTDIR)/usr/local/lib
	install -d $(DESTDIR)/usr/local/include
	install -m 644 $(LIBRARY) $(DESTDIR)/usr/local/lib/
	install -m 644 $(STATIC_LIB) $(DESTDIR)/usr/local/lib/
	install -m 644 $(HEADERS) $(DESTDIR)/usr/local/include/
	ldconfig

# Clean build artifacts
clean:
	rm -f $(OBJECTS) $(LIBRARY) $(STATIC_LIB) $(TEST_PROG) $(EXAMPLE_PROG)
	rm -f test_dma_spi.c example_stereo_display.c
	rm -rf build dist *.egg-info
	rm -f *.so
	$(PYTHON) setup.py clean --all 2>/dev/null || true

# Performance test
perf-test: $(TEST_PROG)
	sudo perf stat -e cycles,instructions,cache-misses,branch-misses ./$(TEST_PROG)

# Memory check with valgrind
memcheck: $(TEST_PROG)
	valgrind --leak-check=full --show-leak-kinds=all ./$(TEST_PROG)

# Generate documentation
docs:
	doxygen -g dma_spi.doxy 2>/dev/null || true
	echo "PROJECT_NAME = \"DMA SPI Driver\"" >> dma_spi.doxy
	echo "INPUT = dma_spi.h dma_spi.c" >> dma_spi.doxy
	echo "GENERATE_HTML = YES" >> dma_spi.doxy
	echo "GENERATE_LATEX = NO" >> dma_spi.doxy
	doxygen dma_spi.doxy

# Help target
help:
	@echo "DMA SPI Driver Makefile"
	@echo "======================="
	@echo ""
	@echo "Targets:"
	@echo "  all            - Build shared library, static library, and Python module"
	@echo "  $(LIBRARY)     - Build shared library only"
	@echo "  $(STATIC_LIB)  - Build static library only"
	@echo "  python         - Build Python extension module"
	@echo "  install        - Install libraries and headers"
	@echo "  install-python - Install Python module"
	@echo "  test           - Build and run test program"
	@echo "  example        - Build and run example program"
	@echo "  perf-test      - Run performance analysis"
	@echo "  memcheck       - Run memory leak check"
	@echo "  docs           - Generate documentation"
	@echo "  clean          - Remove build artifacts"
	@echo "  help           - Show this message"
	@echo ""
	@echo "Options:"
	@echo "  DEBUG=1        - Build with debug symbols and sanitizers"
	@echo ""
	@echo "Examples:"
	@echo "  make                    - Build everything"
	@echo "  make DEBUG=1 test       - Build and run tests in debug mode"
	@echo "  sudo make install       - Install system-wide"
	@echo "  make install-python     - Install Python module"

# Test target
test: $(TEST_PROG)
	./$(TEST_PROG)

# Example target
example: $(EXAMPLE_PROG)
	./$(EXAMPLE_PROG)

.PHONY: all python install install-python clean test example perf-test memcheck docs help