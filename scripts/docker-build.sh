#!/bin/bash

# Docker build script for ChatterPi AI
# Supports building for both Jetson and Raspberry Pi platforms

set -e

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Default values
PLATFORM="jetson"
TARGET="production"
TAG="latest"
PUSH=false
NO_CACHE=false

# Parse command line arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --platform)
            PLATFORM="$2"
            shift 2
            ;;
        --target)
            TARGET="$2"
            shift 2
            ;;
        --tag)
            TAG="$2"
            shift 2
            ;;
        --push)
            PUSH=true
            shift
            ;;
        --no-cache)
            NO_CACHE=true
            shift
            ;;
        --help)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --platform <jetson|raspberry>  Platform to build for (default: jetson)"
            echo "  --target <production|development|test>  Build target (default: production)"
            echo "  --tag <tag>                     Docker image tag (default: latest)"
            echo "  --push                          Push image to registry"
            echo "  --no-cache                      Build without cache"
            echo "  --help                          Show this help message"
            exit 0
            ;;
        *)
            echo -e "${RED}Unknown option: $1${NC}"
            exit 1
            ;;
    esac
done

# Validate platform
if [[ "$PLATFORM" != "jetson" && "$PLATFORM" != "raspberry" ]]; then
    echo -e "${RED}Invalid platform: $PLATFORM${NC}"
    echo "Valid platforms: jetson, raspberry"
    exit 1
fi

# Validate target
if [[ "$TARGET" != "production" && "$TARGET" != "development" && "$TARGET" != "test" ]]; then
    echo -e "${RED}Invalid target: $TARGET${NC}"
    echo "Valid targets: production, development, test"
    exit 1
fi

# Set image name based on platform and target
IMAGE_NAME="chatterpi-ai"
if [[ "$TARGET" != "production" ]]; then
    IMAGE_NAME="${IMAGE_NAME}-${TARGET}"
fi
IMAGE_NAME="${IMAGE_NAME}-${PLATFORM}"
FULL_IMAGE_NAME="${IMAGE_NAME}:${TAG}"

echo -e "${GREEN}Building ChatterPi AI Docker image${NC}"
echo "Platform: $PLATFORM"
echo "Target: $TARGET"
echo "Image: $FULL_IMAGE_NAME"
echo ""

# Build command
BUILD_CMD="docker build"
BUILD_CMD="$BUILD_CMD --build-arg PLATFORM=$PLATFORM"
BUILD_CMD="$BUILD_CMD --target $TARGET"
BUILD_CMD="$BUILD_CMD -t $FULL_IMAGE_NAME"

if [ "$NO_CACHE" = true ]; then
    BUILD_CMD="$BUILD_CMD --no-cache"
fi

BUILD_CMD="$BUILD_CMD -f Dockerfile ."

# Execute build
echo -e "${YELLOW}Executing build command:${NC}"
echo "$BUILD_CMD"
echo ""

$BUILD_CMD

if [ $? -eq 0 ]; then
    echo -e "${GREEN}✓ Build successful!${NC}"

    # Show image info
    echo ""
    echo "Image details:"
    docker images | grep $IMAGE_NAME | head -1

    # Push if requested
    if [ "$PUSH" = true ]; then
        echo ""
        echo -e "${YELLOW}Pushing image to registry...${NC}"
        docker push $FULL_IMAGE_NAME
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✓ Push successful!${NC}"
        else
            echo -e "${RED}✗ Push failed!${NC}"
            exit 1
        fi
    fi

    echo ""
    echo -e "${GREEN}To run the container:${NC}"
    if [[ "$PLATFORM" == "jetson" ]]; then
        echo "docker-compose up -d chatterpi"
    else
        echo "PLATFORM=raspberry docker-compose up -d chatterpi"
    fi

    if [[ "$TARGET" == "development" ]]; then
        echo ""
        echo -e "${GREEN}To run in development mode:${NC}"
        echo "docker-compose --profile dev up chatterpi-dev"
    fi
else
    echo -e "${RED}✗ Build failed!${NC}"
    exit 1
fi