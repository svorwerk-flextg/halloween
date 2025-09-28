#!/bin/bash

# ChatterPi Eyes Test Runner Script
# Runs the complete test suite with coverage reporting and performance benchmarks

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Test configuration
TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$TEST_DIR")"
COVERAGE_DIR="$TEST_DIR/coverage"
REPORT_DIR="$TEST_DIR/reports"

# Default values
RUN_UNIT=true
RUN_INTEGRATION=false
RUN_PERFORMANCE=false
RUN_ALL=false
GENERATE_HTML=false
VERBOSE=false
PARALLEL=false
MARKERS=""
FAILED_TESTS=0

# Print banner
print_banner() {
    echo -e "${BLUE}"
    echo "════════════════════════════════════════════"
    echo "   ChatterPi Eyes Test Suite"
    echo "   Comprehensive Testing Framework"
    echo "════════════════════════════════════════════"
    echo -e "${NC}"
}

# Print usage
usage() {
    cat << EOF
Usage: $0 [OPTIONS]

OPTIONS:
    -a, --all           Run all tests (unit, integration, performance)
    -u, --unit          Run unit tests only (default)
    -i, --integration   Run integration tests
    -p, --performance   Run performance benchmarks
    -c, --coverage      Generate HTML coverage report
    -v, --verbose       Verbose output
    -x, --parallel      Run tests in parallel
    -m, --markers       Additional pytest markers
    -h, --help          Show this help message

EXAMPLES:
    $0                  # Run unit tests with coverage
    $0 --all            # Run complete test suite
    $0 -i -p            # Run integration and performance tests
    $0 -u -c            # Run unit tests with HTML coverage report
    $0 -m "not slow"    # Run tests excluding slow tests

EOF
    exit 0
}

# Parse command line arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        -a|--all)
            RUN_ALL=true
            RUN_UNIT=true
            RUN_INTEGRATION=true
            RUN_PERFORMANCE=true
            shift
            ;;
        -u|--unit)
            RUN_UNIT=true
            shift
            ;;
        -i|--integration)
            RUN_INTEGRATION=true
            shift
            ;;
        -p|--performance)
            RUN_PERFORMANCE=true
            shift
            ;;
        -c|--coverage)
            GENERATE_HTML=true
            shift
            ;;
        -v|--verbose)
            VERBOSE=true
            shift
            ;;
        -x|--parallel)
            PARALLEL=true
            shift
            ;;
        -m|--markers)
            MARKERS="$2"
            shift 2
            ;;
        -h|--help)
            usage
            ;;
        *)
            echo "Unknown option: $1"
            usage
            ;;
    esac
done

# Setup environment
setup_environment() {
    echo -e "${YELLOW}Setting up test environment...${NC}"

    # Create directories
    mkdir -p "$COVERAGE_DIR"
    mkdir -p "$REPORT_DIR"

    # Set Python path
    export PYTHONPATH="$PROJECT_ROOT:$PYTHONPATH"

    # Check dependencies
    echo "Checking test dependencies..."
    python3 -c "import pytest" || pip3 install pytest
    python3 -c "import pytest_asyncio" || pip3 install pytest-asyncio
    python3 -c "import pytest_cov" || pip3 install pytest-cov
    python3 -c "import pytest_benchmark" || pip3 install pytest-benchmark

    if [ "$PARALLEL" = true ]; then
        python3 -c "import pytest_xdist" || pip3 install pytest-xdist
    fi

    echo -e "${GREEN}Environment ready!${NC}"
}

# Build pytest command
build_pytest_command() {
    local cmd="python3 -m pytest"

    # Add coverage options
    cmd="$cmd --cov=$PROJECT_ROOT --cov-report=term-missing"

    if [ "$GENERATE_HTML" = true ]; then
        cmd="$cmd --cov-report=html:$COVERAGE_DIR/html"
    fi

    cmd="$cmd --cov-report=json:$COVERAGE_DIR/coverage.json"

    # Add verbosity
    if [ "$VERBOSE" = true ]; then
        cmd="$cmd -vv"
    else
        cmd="$cmd -v"
    fi

    # Add parallel execution
    if [ "$PARALLEL" = true ]; then
        cmd="$cmd -n auto"
    fi

    # Add benchmark options
    cmd="$cmd --benchmark-only --benchmark-autosave"

    # Add junit output for CI
    cmd="$cmd --junit-xml=$REPORT_DIR/junit.xml"

    # Add custom markers if provided
    if [ -n "$MARKERS" ]; then
        cmd="$cmd -m \"$MARKERS\""
    fi

    echo "$cmd"
}

# Run unit tests
run_unit_tests() {
    echo -e "\n${BLUE}═══ Running Unit Tests ═══${NC}"

    local cmd=$(build_pytest_command)
    cmd="$cmd -m unit"
    cmd="$cmd $TEST_DIR/test_hal.py $TEST_DIR/test_renderer.py"
    cmd="$cmd $TEST_DIR/test_animation.py $TEST_DIR/test_network.py"

    echo "Command: $cmd"

    if eval $cmd; then
        echo -e "${GREEN}✓ Unit tests passed!${NC}"
    else
        echo -e "${RED}✗ Unit tests failed!${NC}"
        FAILED_TESTS=$((FAILED_TESTS + 1))
    fi
}

# Run integration tests
run_integration_tests() {
    echo -e "\n${BLUE}═══ Running Integration Tests ═══${NC}"

    local cmd=$(build_pytest_command)
    cmd="$cmd -m integration"
    cmd="$cmd $TEST_DIR/test_integration.py"

    echo "Command: $cmd"

    if eval $cmd; then
        echo -e "${GREEN}✓ Integration tests passed!${NC}"
    else
        echo -e "${RED}✗ Integration tests failed!${NC}"
        FAILED_TESTS=$((FAILED_TESTS + 1))
    fi
}

# Run performance tests
run_performance_tests() {
    echo -e "\n${BLUE}═══ Running Performance Tests ═══${NC}"

    local cmd="python3 -m pytest"
    cmd="$cmd -m performance"
    cmd="$cmd --benchmark-only"
    cmd="$cmd --benchmark-autosave"
    cmd="$cmd --benchmark-json=$REPORT_DIR/benchmark.json"

    if [ "$VERBOSE" = true ]; then
        cmd="$cmd -vv"
    fi

    cmd="$cmd $TEST_DIR"

    echo "Command: $cmd"

    if eval $cmd; then
        echo -e "${GREEN}✓ Performance tests passed!${NC}"
        echo -e "\n${YELLOW}Performance Report:${NC}"
        python3 -m pytest_benchmark compare --group-by=name
    else
        echo -e "${RED}✗ Performance tests failed!${NC}"
        FAILED_TESTS=$((FAILED_TESTS + 1))
    fi
}

# Memory leak detection
check_memory_leaks() {
    echo -e "\n${BLUE}═══ Memory Leak Detection ═══${NC}"

    cat > "$TEST_DIR/check_memory.py" << 'EOF'
import tracemalloc
import gc
import sys
sys.path.insert(0, '..')

def check_component(name, factory):
    """Check a component for memory leaks."""
    gc.collect()
    tracemalloc.start()

    snapshot1 = tracemalloc.take_snapshot()

    # Create and destroy many instances
    for _ in range(100):
        obj = factory()
        del obj

    gc.collect()
    snapshot2 = tracemalloc.take_snapshot()

    top_stats = snapshot2.compare_to(snapshot1, 'lineno')

    print(f"\n{name} Memory Analysis:")
    total_diff = 0
    for stat in top_stats[:5]:
        if stat.size_diff > 0:
            print(f"  {stat.filename}:{stat.lineno}: +{stat.size_diff / 1024:.1f} KB")
            total_diff += stat.size_diff

    if total_diff > 1024 * 1024:  # 1MB threshold
        print(f"  ⚠️  Potential memory leak: {total_diff / 1024 / 1024:.1f} MB growth")
        return False
    else:
        print(f"  ✓ No significant memory leaks detected")
        return True

    tracemalloc.stop()

# Test components
from animation import ProceduralAnimator
from display import EyeRenderer, RenderConfig
from core.events.bus import EventBus

all_good = True
all_good &= check_component("ProceduralAnimator", lambda: ProceduralAnimator())
all_good &= check_component("EyeRenderer", lambda: EyeRenderer(RenderConfig()))
all_good &= check_component("EventBus", lambda: EventBus())

sys.exit(0 if all_good else 1)
EOF

    if python3 "$TEST_DIR/check_memory.py"; then
        echo -e "${GREEN}✓ No memory leaks detected!${NC}"
    else
        echo -e "${YELLOW}⚠️  Potential memory leaks detected${NC}"
    fi

    rm -f "$TEST_DIR/check_memory.py"
}

# Generate test summary
generate_summary() {
    echo -e "\n${BLUE}═══ Test Summary ═══${NC}"

    # Parse coverage data
    if [ -f "$COVERAGE_DIR/coverage.json" ]; then
        coverage_percent=$(python3 -c "
import json
with open('$COVERAGE_DIR/coverage.json') as f:
    data = json.load(f)
    print(f\"{data['totals']['percent_covered']:.1f}%\")
")
        echo -e "Code Coverage: ${GREEN}$coverage_percent${NC}"
    fi

    # Count test results
    if [ -f "$REPORT_DIR/junit.xml" ]; then
        test_count=$(python3 -c "
import xml.etree.ElementTree as ET
tree = ET.parse('$REPORT_DIR/junit.xml')
root = tree.getroot()
print(f\"Tests: {root.attrib.get('tests', '0')}\")
print(f\"Failures: {root.attrib.get('failures', '0')}\")
print(f\"Errors: {root.attrib.get('errors', '0')}\")
print(f\"Time: {float(root.attrib.get('time', '0')):.2f}s\")
")
        echo "$test_count"
    fi

    # Performance summary
    if [ -f "$REPORT_DIR/benchmark.json" ]; then
        echo -e "\n${YELLOW}Performance Highlights:${NC}"
        python3 -c "
import json
with open('$REPORT_DIR/benchmark.json') as f:
    data = json.load(f)
    benchmarks = data.get('benchmarks', [])
    for b in benchmarks[:5]:
        name = b['name'].split('::')[-1]
        time = b['stats']['mean'] * 1000
        print(f\"  {name}: {time:.2f}ms\")
"
    fi

    # HTML report link
    if [ "$GENERATE_HTML" = true ]; then
        echo -e "\n${BLUE}HTML Coverage Report: file://$COVERAGE_DIR/html/index.html${NC}"
    fi
}

# Cleanup function
cleanup() {
    echo -e "\n${YELLOW}Cleaning up...${NC}"
    find "$TEST_DIR" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
    find "$TEST_DIR" -type f -name "*.pyc" -delete 2>/dev/null || true
    rm -f "$TEST_DIR/.coverage" 2>/dev/null || true
}

# Main execution
main() {
    print_banner
    setup_environment

    # Run requested tests
    if [ "$RUN_UNIT" = true ]; then
        run_unit_tests
    fi

    if [ "$RUN_INTEGRATION" = true ]; then
        run_integration_tests
    fi

    if [ "$RUN_PERFORMANCE" = true ]; then
        run_performance_tests
    fi

    # Additional checks
    check_memory_leaks

    # Generate summary
    generate_summary

    # Cleanup
    cleanup

    # Exit with appropriate code
    if [ $FAILED_TESTS -eq 0 ]; then
        echo -e "\n${GREEN}════ All tests passed! ════${NC}"
        exit 0
    else
        echo -e "\n${RED}════ $FAILED_TESTS test suite(s) failed! ════${NC}"
        exit 1
    fi
}

# Trap errors
trap 'echo -e "${RED}Test execution failed!${NC}"' ERR

# Run main
main "$@"