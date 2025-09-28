#!/usr/bin/env python3
"""
Example API endpoints for runtime eyes configuration management.

This module demonstrates how to integrate the eyes configuration
system with a REST API (using FastAPI as an example).
"""

import asyncio
from typing import Dict, Any, Optional
from pathlib import Path
import sys

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

try:
    from fastapi import FastAPI, HTTPException, Body, Query
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel, Field
    import uvicorn
except ImportError:
    print("FastAPI not installed. Install with: pip install fastapi uvicorn")
    sys.exit(1)

from eyes.config import (
    get_config,
    get_config_manager,
    update_config,
    reload_config,
    EyesConfig
)


# FastAPI app
app = FastAPI(title="ChatterPi Eyes Configuration API", version="1.0.0")

# Configuration manager
config_manager = get_config_manager()


# ==================== Request/Response Models ====================

class ConfigUpdateRequest(BaseModel):
    """Request model for configuration updates."""
    updates: Dict[str, Any] = Field(
        ...,
        description="Dictionary of configuration updates with dot notation keys",
        example={
            "animation.target_fps": 45,
            "left_eye.display.brightness": 0.8,
            "network.udp_port": 6000
        }
    )


class ConfigResponse(BaseModel):
    """Response model for configuration queries."""
    success: bool
    message: str
    config: Optional[Dict[str, Any]] = None


class StatusResponse(BaseModel):
    """Response model for system status."""
    platform: str
    eyes_enabled: Dict[str, bool]
    animation_mode: str
    target_fps: int
    network_protocol: str
    performance_metrics: Optional[Dict[str, Any]] = None


# ==================== API Endpoints ====================

@app.get("/", response_model=Dict[str, str])
async def root():
    """Root endpoint with API information."""
    return {
        "name": "ChatterPi Eyes Configuration API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health"
    }


@app.get("/health", response_model=Dict[str, Any])
async def health_check():
    """Health check endpoint."""
    config = get_config()
    return {
        "status": "healthy",
        "platform": config.platform,
        "left_eye_enabled": config.left_eye.enabled,
        "right_eye_enabled": config.right_eye.enabled
    }


@app.get("/config", response_model=Dict[str, Any])
async def get_configuration(
    section: Optional[str] = Query(None, description="Config section to retrieve")
):
    """Get current configuration or a specific section.

    Args:
        section: Optional section name (e.g., 'animation', 'left_eye', 'network')

    Returns:
        Current configuration as JSON.
    """
    config = get_config()

    if section:
        if hasattr(config, section):
            section_config = getattr(config, section)
            return section_config.model_dump()
        else:
            raise HTTPException(status_code=404, detail=f"Section '{section}' not found")

    return config.model_dump()


@app.post("/config", response_model=ConfigResponse)
async def update_configuration(request: ConfigUpdateRequest):
    """Update configuration parameters at runtime.

    Example request body:
    {
        "updates": {
            "animation.target_fps": 45,
            "left_eye.display.brightness": 0.8
        }
    }
    """
    try:
        success = update_config(request.updates)
        if success:
            return ConfigResponse(
                success=True,
                message=f"Successfully updated {len(request.updates)} parameters",
                config=request.updates
            )
        else:
            return ConfigResponse(
                success=False,
                message="Failed to update configuration",
                config=None
            )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/config/reload", response_model=ConfigResponse)
async def reload_configuration():
    """Reload configuration from file."""
    try:
        reloaded = reload_config()
        if reloaded:
            return ConfigResponse(
                success=True,
                message="Configuration reloaded from file",
                config=None
            )
        else:
            return ConfigResponse(
                success=True,
                message="Configuration file unchanged",
                config=None
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/config/schema", response_model=Dict[str, Any])
async def get_config_schema():
    """Get configuration schema with field descriptions."""
    return EyesConfig.model_json_schema()


@app.get("/status", response_model=StatusResponse)
async def get_status():
    """Get system status summary."""
    config = get_config()

    return StatusResponse(
        platform=config.platform,
        eyes_enabled={
            "left": config.left_eye.enabled,
            "right": config.right_eye.enabled
        },
        animation_mode=config.animation.mode,
        target_fps=config.animation.target_fps,
        network_protocol=config.network.protocol,
        performance_metrics={
            "frame_buffers": config.performance.frame_buffer_count,
            "dma_enabled": config.performance.enable_dma,
            "memory_pool_mb": config.performance.memory_pool_size / 1e6
        }
    )


# ==================== Eye-Specific Endpoints ====================

@app.get("/eyes/{eye_name}", response_model=Dict[str, Any])
async def get_eye_config(eye_name: str):
    """Get configuration for a specific eye.

    Args:
        eye_name: 'left' or 'right'
    """
    config = get_config()

    if eye_name == "left":
        return config.left_eye.model_dump()
    elif eye_name == "right":
        return config.right_eye.model_dump()
    else:
        raise HTTPException(status_code=404, detail=f"Eye '{eye_name}' not found")


@app.post("/eyes/{eye_name}/enable", response_model=ConfigResponse)
async def enable_eye(eye_name: str):
    """Enable a specific eye."""
    if eye_name not in ["left", "right"]:
        raise HTTPException(status_code=404, detail=f"Eye '{eye_name}' not found")

    updates = {f"{eye_name}_eye.enabled": True}
    success = update_config(updates)

    return ConfigResponse(
        success=success,
        message=f"{eye_name.capitalize()} eye enabled" if success else "Failed to enable eye",
        config=updates if success else None
    )


@app.post("/eyes/{eye_name}/disable", response_model=ConfigResponse)
async def disable_eye(eye_name: str):
    """Disable a specific eye."""
    if eye_name not in ["left", "right"]:
        raise HTTPException(status_code=404, detail=f"Eye '{eye_name}' not found")

    updates = {f"{eye_name}_eye.enabled": False}
    success = update_config(updates)

    return ConfigResponse(
        success=success,
        message=f"{eye_name.capitalize()} eye disabled" if success else "Failed to disable eye",
        config=updates if success else None
    )


# ==================== Animation Endpoints ====================

@app.post("/animation/mode/{mode}", response_model=ConfigResponse)
async def set_animation_mode(mode: str):
    """Set animation mode.

    Args:
        mode: One of 'realistic', 'cartoon', 'minimal', 'custom'
    """
    valid_modes = ["realistic", "cartoon", "minimal", "custom"]
    if mode not in valid_modes:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid mode. Must be one of: {', '.join(valid_modes)}"
        )

    updates = {"animation.mode": mode}
    success = update_config(updates)

    return ConfigResponse(
        success=success,
        message=f"Animation mode set to '{mode}'" if success else "Failed to set mode",
        config=updates if success else None
    )


@app.post("/animation/fps/{fps}", response_model=ConfigResponse)
async def set_target_fps(fps: int):
    """Set target FPS.

    Args:
        fps: Target frames per second (10-120)
    """
    if not 10 <= fps <= 120:
        raise HTTPException(status_code=400, detail="FPS must be between 10 and 120")

    updates = {"animation.target_fps": fps}
    success = update_config(updates)

    return ConfigResponse(
        success=success,
        message=f"Target FPS set to {fps}" if success else "Failed to set FPS",
        config=updates if success else None
    )


# ==================== Display Endpoints ====================

@app.post("/display/brightness/{brightness}", response_model=ConfigResponse)
async def set_display_brightness(
    brightness: float,
    eye: Optional[str] = Query(None, description="Specific eye (left/right) or both if not specified")
):
    """Set display brightness.

    Args:
        brightness: Brightness value (0.0-1.0)
        eye: Optional specific eye to adjust
    """
    if not 0.0 <= brightness <= 1.0:
        raise HTTPException(status_code=400, detail="Brightness must be between 0.0 and 1.0")

    updates = {}
    if eye in ["left", "right"]:
        updates[f"{eye}_eye.display.brightness"] = brightness
    else:
        updates["left_eye.display.brightness"] = brightness
        updates["right_eye.display.brightness"] = brightness

    success = update_config(updates)

    return ConfigResponse(
        success=success,
        message=f"Brightness set to {brightness}" if success else "Failed to set brightness",
        config=updates if success else None
    )


# ==================== Preset Configurations ====================

@app.post("/presets/{preset_name}", response_model=ConfigResponse)
async def apply_preset(preset_name: str):
    """Apply a preset configuration.

    Available presets:
    - 'halloween': Spooky settings for Halloween
    - 'friendly': Friendly, non-threatening appearance
    - 'performance': Optimized for performance
    - 'quality': Maximum quality settings
    """
    presets = {
        "halloween": {
            "animation.mode": "realistic",
            "animation.idle_movement_scale": 0.2,
            "left_eye.iris_color": [150, 50, 50],  # Red tint
            "right_eye.iris_color": [150, 50, 50],
            "animation.blink_interval_min": 4.0,
            "animation.blink_interval_max": 8.0
        },
        "friendly": {
            "animation.mode": "cartoon",
            "animation.idle_movement_scale": 0.3,
            "left_eye.iris_color": [100, 150, 200],  # Blue
            "right_eye.iris_color": [100, 150, 200],
            "animation.blink_interval_min": 2.0,
            "animation.blink_interval_max": 4.0
        },
        "performance": {
            "animation.mode": "minimal",
            "animation.target_fps": 30,
            "animation.enable_motion_blur": False,
            "animation.enable_shadows": False,
            "animation.enable_reflections": False,
            "performance.enable_frame_skip": True,
            "performance.enable_adaptive_quality": True
        },
        "quality": {
            "animation.mode": "realistic",
            "animation.target_fps": 60,
            "animation.enable_motion_blur": True,
            "animation.enable_shadows": True,
            "animation.enable_reflections": True,
            "performance.enable_frame_skip": False,
            "performance.enable_adaptive_quality": False
        }
    }

    if preset_name not in presets:
        raise HTTPException(
            status_code=404,
            detail=f"Preset '{preset_name}' not found. Available: {', '.join(presets.keys())}"
        )

    updates = presets[preset_name]
    success = update_config(updates)

    return ConfigResponse(
        success=success,
        message=f"Applied '{preset_name}' preset" if success else "Failed to apply preset",
        config=updates if success else None
    )


# ==================== WebSocket Support (for real-time updates) ====================

try:
    from fastapi import WebSocket, WebSocketDisconnect

    @app.websocket("/ws/config")
    async def websocket_config_updates(websocket: WebSocket):
        """WebSocket endpoint for real-time configuration updates."""
        await websocket.accept()

        # Register callback for configuration changes
        async def on_config_change(config):
            await websocket.send_json({
                "event": "config_changed",
                "data": config.model_dump()
            })

        config_manager.register_callback(on_config_change)

        try:
            while True:
                # Receive updates from client
                data = await websocket.receive_json()

                if data.get("action") == "update":
                    updates = data.get("updates", {})
                    success = update_config(updates)
                    await websocket.send_json({
                        "event": "update_result",
                        "success": success,
                        "updates": updates
                    })

                elif data.get("action") == "reload":
                    reload_config()
                    await websocket.send_json({
                        "event": "reloaded",
                        "config": get_config().model_dump()
                    })

        except WebSocketDisconnect:
            config_manager.unregister_callback(on_config_change)

except ImportError:
    pass  # WebSocket support optional


# ==================== Main ====================

if __name__ == "__main__":
    print("\n" + "="*60)
    print(" ChatterPi Eyes Configuration API")
    print("="*60)
    print("\nStarting API server...")
    print("Documentation available at: http://localhost:8000/docs")
    print("Press Ctrl+C to stop\n")

    # Run server
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")