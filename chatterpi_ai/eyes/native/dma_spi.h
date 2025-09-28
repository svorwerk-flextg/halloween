// DMA-based SPI transfer driver header file
// Provides zero-copy DMA transfers for dual display systems

#ifndef DMA_SPI_H
#define DMA_SPI_H

#ifdef __cplusplus
extern "C" {
#endif

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>

// Display type enumeration
typedef enum {
    DISPLAY_OLED_SSD1351 = 0,  // 128x128 OLED display
    DISPLAY_TFT_ST7735,         // 128x128 TFT display (green tab)
    DISPLAY_IPS_ST7789,         // 240x240 IPS display
    DISPLAY_TYPE_COUNT
} display_type_t;

// DMA address type (platform-specific)
typedef uintptr_t dma_addr_t;

// Transfer statistics structure
typedef struct {
    uint64_t frames_sent;       // Total frames transmitted
    uint64_t bytes_sent;        // Total bytes transmitted
    uint64_t transfer_errors;   // Number of transfer errors
    uint32_t avg_fps;          // Average frames per second
    uint32_t min_latency_us;   // Minimum transfer latency
    uint32_t max_latency_us;   // Maximum transfer latency
    uint32_t avg_latency_us;   // Average transfer latency
} dma_spi_stats_t;

// Configuration structure for advanced setup
typedef struct {
    uint32_t speed_hz;         // SPI clock speed in Hz
    uint16_t width;           // Display width in pixels
    uint16_t height;          // Display height in pixels
    uint8_t  dc_pin;          // Data/Command GPIO pin
    uint8_t  reset_pin;       // Reset GPIO pin
    bool     use_dma;         // Enable DMA transfers
    bool     use_irq;         // Enable interrupt-driven completion
    uint32_t dma_threshold;   // Minimum size for DMA transfer
    uint8_t  num_buffers;     // Number of DMA buffers (2-4)
} dma_spi_config_t;

// Completion callback function type
typedef void (*dma_spi_callback_t)(int display_id, void *user_data);

// Core API Functions

/**
 * Initialize a display with DMA support
 * @param display_id Display identifier (0 or 1)
 * @param type Display type from display_type_t enum
 * @param speed_hz SPI clock speed (0 for default)
 * @return 0 on success, negative errno on failure
 */
int dma_spi_init_display(int display_id, display_type_t type, uint32_t speed_hz);

/**
 * Initialize display with custom configuration
 * @param display_id Display identifier (0 or 1)
 * @param config Custom configuration structure
 * @return 0 on success, negative errno on failure
 */
int dma_spi_init_display_custom(int display_id, const dma_spi_config_t *config);

/**
 * Send a frame to a single display using DMA
 * @param display_id Display identifier (0 or 1)
 * @param pixels Pointer to RGB565 pixel data
 * @param swap_bytes True to swap byte order for display
 * @return 0 on success, negative errno on failure
 */
int dma_spi_send_frame(int display_id, const uint16_t *pixels, bool swap_bytes);

/**
 * Send frames to both displays concurrently
 * @param left_pixels Pixel data for left eye display
 * @param right_pixels Pixel data for right eye display
 * @param swap_bytes True to swap byte order for displays
 * @return 0 on success, negative errno on failure
 */
int dma_spi_send_stereo_frame(const uint16_t *left_pixels,
                              const uint16_t *right_pixels,
                              bool swap_bytes);

/**
 * Send frame asynchronously with completion callback
 * @param display_id Display identifier (0 or 1)
 * @param pixels Pointer to RGB565 pixel data
 * @param swap_bytes True to swap byte order
 * @param callback Function to call on completion (can be NULL)
 * @param user_data User data passed to callback
 * @return 0 on success, negative errno on failure
 */
int dma_spi_send_frame_async(int display_id, const uint16_t *pixels,
                             bool swap_bytes, dma_spi_callback_t callback,
                             void *user_data);

/**
 * Wait for vertical sync (transfer completion)
 * @param display_id Display identifier (0 or 1)
 * @return 0 on success, negative errno on failure
 */
int dma_spi_wait_vsync(int display_id);

/**
 * Wait for both displays to complete transfer
 * @return 0 on success, negative errno on failure
 */
int dma_spi_wait_vsync_stereo(void);

/**
 * Get transfer statistics for a display
 * @param display_id Display identifier (0 or 1)
 * @param stats Pointer to statistics structure to fill
 * @return 0 on success, negative errno on failure
 */
int dma_spi_get_stats(int display_id, dma_spi_stats_t *stats);

/**
 * Reset statistics counters for a display
 * @param display_id Display identifier (0 or 1)
 * @return 0 on success, negative errno on failure
 */
int dma_spi_reset_stats(int display_id);

/**
 * Set display window for partial updates
 * @param display_id Display identifier (0 or 1)
 * @param x Starting X coordinate
 * @param y Starting Y coordinate
 * @param width Window width
 * @param height Window height
 * @return 0 on success, negative errno on failure
 */
int dma_spi_set_window(int display_id, uint16_t x, uint16_t y,
                       uint16_t width, uint16_t height);

/**
 * Send raw command to display
 * @param display_id Display identifier (0 or 1)
 * @param cmd Command byte
 * @param data Command data (can be NULL)
 * @param len Data length in bytes
 * @return 0 on success, negative errno on failure
 */
int dma_spi_send_command(int display_id, uint8_t cmd,
                         const uint8_t *data, size_t len);

/**
 * Enable/disable display power saving mode
 * @param display_id Display identifier (0 or 1)
 * @param enable True to enable power saving
 * @return 0 on success, negative errno on failure
 */
int dma_spi_set_power_save(int display_id, bool enable);

/**
 * Set display brightness (if supported)
 * @param display_id Display identifier (0 or 1)
 * @param brightness Brightness level (0-255)
 * @return 0 on success, negative errno on failure
 */
int dma_spi_set_brightness(int display_id, uint8_t brightness);

/**
 * Get current frame buffer for direct writing
 * @param display_id Display identifier (0 or 1)
 * @return Pointer to frame buffer, NULL on error
 */
uint16_t* dma_spi_get_framebuffer(int display_id);

/**
 * Swap frame buffers (for double/triple buffering)
 * @param display_id Display identifier (0 or 1)
 * @return 0 on success, negative errno on failure
 */
int dma_spi_swap_buffers(int display_id);

/**
 * Clean up specific display resources
 * @param display_id Display identifier (0 or 1)
 */
void dma_spi_cleanup_display(int display_id);

/**
 * Clean up all displays and global resources
 */
void dma_spi_cleanup(void);

// Utility Functions

/**
 * Convert RGB888 to RGB565 with optional dithering
 * @param dst Destination RGB565 buffer
 * @param src Source RGB888 buffer
 * @param count Number of pixels
 * @param dither Enable dithering for better quality
 */
void dma_spi_rgb888_to_rgb565(uint16_t *dst, const uint8_t *src,
                              size_t count, bool dither);

/**
 * Scale image with bilinear interpolation
 * @param dst Destination buffer
 * @param dst_w Destination width
 * @param dst_h Destination height
 * @param src Source buffer
 * @param src_w Source width
 * @param src_h Source height
 */
void dma_spi_scale_bilinear(uint16_t *dst, uint16_t dst_w, uint16_t dst_h,
                            const uint16_t *src, uint16_t src_w, uint16_t src_h);

/**
 * Apply gamma correction to frame
 * @param pixels Pixel buffer to modify in-place
 * @param count Number of pixels
 * @param gamma Gamma value (typically 2.2)
 */
void dma_spi_apply_gamma(uint16_t *pixels, size_t count, float gamma);

// Performance monitoring

/**
 * Get current FPS rate
 * @param display_id Display identifier (0 or 1)
 * @return Current FPS, 0 on error
 */
float dma_spi_get_fps(int display_id);

/**
 * Get DMA utilization percentage
 * @param display_id Display identifier (0 or 1)
 * @return DMA utilization (0-100), -1 on error
 */
int dma_spi_get_dma_utilization(int display_id);

/**
 * Get CPU usage percentage
 * @return CPU usage (0-100), -1 on error
 */
int dma_spi_get_cpu_usage(void);

// Debug and diagnostic functions

/**
 * Enable debug logging
 * @param enable True to enable debug output
 */
void dma_spi_set_debug(bool enable);

/**
 * Dump display configuration
 * @param display_id Display identifier (0 or 1)
 */
void dma_spi_dump_config(int display_id);

/**
 * Run display self-test
 * @param display_id Display identifier (0 or 1)
 * @return 0 on success, negative errno on failure
 */
int dma_spi_self_test(int display_id);

// Version information

/**
 * Get driver version string
 * @return Version string
 */
const char* dma_spi_get_version(void);

/**
 * Check if DMA is supported on this platform
 * @return True if DMA is available
 */
bool dma_spi_is_dma_available(void);

/**
 * Get maximum supported SPI speed for platform
 * @return Maximum speed in Hz
 */
uint32_t dma_spi_get_max_speed(void);

#ifdef __cplusplus
}
#endif

#endif // DMA_SPI_H