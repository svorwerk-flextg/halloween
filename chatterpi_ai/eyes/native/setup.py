#!/usr/bin/env python3
"""
Setup script for building the DMA SPI native extension module.
This module provides hardware-accelerated SPI transfers using DMA for dual displays.
"""

from setuptools import setup, Extension
import platform
import os
import sys

# Detect platform and architecture
PLATFORM = platform.system()
MACHINE = platform.machine()

# Check if running on Raspberry Pi
def is_raspberry_pi():
    try:
        with open('/proc/cpuinfo', 'r') as f:
            for line in f:
                if 'BCM' in line or 'Raspberry' in line:
                    return True
    except:
        pass
    return False

# Platform-specific compiler flags
extra_compile_args = [
    '-std=c11',
    '-O3',
    '-Wall',
    '-Wextra',
    '-Wno-unused-parameter',
    '-fPIC',
    '-D_GNU_SOURCE',
]

extra_link_args = [
    '-lpthread',
]

# ARM-specific optimizations
if MACHINE.startswith('arm') or MACHINE.startswith('aarch64'):
    extra_compile_args.extend([
        '-march=native',
        '-mtune=native',
        '-mfpu=neon-vfpv4',  # Enable NEON for ARMv7
        '-D__ARM_NEON__',
    ])

    if MACHINE == 'aarch64':
        # ARM64 specific flags
        extra_compile_args.append('-mcpu=native')

# Raspberry Pi specific settings
if is_raspberry_pi():
    extra_compile_args.extend([
        '-DRASPBERRY_PI',
        '-DBCM2835',
    ])

    # Try to link with bcm_host library if available
    if os.path.exists('/opt/vc/include'):
        extra_compile_args.append('-I/opt/vc/include')
        extra_link_args.append('-L/opt/vc/lib')
        extra_link_args.append('-lbcm_host')

# Debug build support
if '--debug' in sys.argv:
    extra_compile_args.extend([
        '-g3',
        '-O0',
        '-DDEBUG',
        '-fsanitize=address',
        '-fsanitize=undefined',
    ])
    extra_link_args.extend([
        '-fsanitize=address',
        '-fsanitize=undefined',
    ])
    sys.argv.remove('--debug')

# Define the extension module
dma_spi_module = Extension(
    'dma_spi',
    sources=['dma_spi.c'],
    include_dirs=['.'],
    extra_compile_args=extra_compile_args,
    extra_link_args=extra_link_args,
    language='c',
)

# Additional utility functions module (optional)
try:
    import numpy

    # If numpy is available, build additional utilities with numpy support
    numpy_include = numpy.get_include()

    utils_module = Extension(
        'dma_spi_utils',
        sources=['dma_spi_utils.c'],
        include_dirs=['.', numpy_include],
        extra_compile_args=extra_compile_args + ['-DUSE_NUMPY'],
        extra_link_args=extra_link_args,
        language='c',
    )

    ext_modules = [dma_spi_module, utils_module]
except ImportError:
    # Build without numpy support
    ext_modules = [dma_spi_module]
    print("Note: Building without NumPy support. Install NumPy for additional features.")

# Package metadata
setup(
    name='dma_spi',
    version='1.0.0',
    description='DMA-accelerated SPI driver for dual display systems',
    long_description="""
    This module provides hardware-accelerated SPI transfers using DMA for dual display systems.
    It dramatically reduces CPU usage compared to software pixel copying by utilizing
    zero-copy DMA transfers and hardware byte swapping where available.

    Features:
    - Zero-copy DMA transfers for minimal CPU usage
    - Concurrent dual display support (SPI0 and SPI1)
    - Triple buffering to prevent tearing
    - Hardware-accelerated byte swapping (NEON/SSE)
    - Interrupt-driven completion notifications
    - Thread-safe operations
    - Support for OLED SSD1351, TFT ST7735, and IPS ST7789 displays
    """,
    author='ChatterPi Team',
    author_email='chatterpi@example.com',
    url='https://github.com/ViennaMike/ChatterPi',
    license='MIT',
    ext_modules=ext_modules,
    py_modules=['dma_spi_test'],  # Optional test module
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Developers',
        'Topic :: System :: Hardware :: Hardware Drivers',
        'License :: OSI Approved :: MIT License',
        'Programming Language :: C',
        'Programming Language :: Python :: 3',
        'Programming Language :: Python :: 3.7',
        'Programming Language :: Python :: 3.8',
        'Programming Language :: Python :: 3.9',
        'Programming Language :: Python :: 3.10',
        'Programming Language :: Python :: 3.11',
        'Operating System :: POSIX :: Linux',
    ],
    python_requires='>=3.7',
    install_requires=[],
    extras_require={
        'numpy': ['numpy>=1.19.0'],
        'dev': [
            'pytest>=6.0',
            'black',
            'flake8',
        ],
    },
    zip_safe=False,
)

# Post-installation message
if 'install' in sys.argv:
    print("\n" + "="*60)
    print("DMA SPI Driver Installation Complete")
    print("="*60)
    print("\nIMPORTANT: System Configuration Required")
    print("-" * 40)
    print("1. Enable SPI in /boot/config.txt:")
    print("   dtparam=spi=on")
    print("   dtparam=spi1=on")
    print("   dtoverlay=spi1-3cs")
    print("\n2. Increase SPI buffer size in /boot/cmdline.txt:")
    print("   Add: spidev.bufsiz=65536")
    print("\n3. For DMA support, ensure your kernel has DMA enabled:")
    print("   Check: ls /sys/class/dma/")
    print("\n4. Run as root or add user to gpio and spi groups:")
    print("   sudo usermod -a -G gpio,spi $USER")
    print("\n5. Reboot for changes to take effect")
    print("="*60 + "\n")