"""
Animation subsystem for ChatterPi eyes.

This module provides procedural animation, state machines, and
emotion-driven eye movement systems.
"""

from .procedural import (
    ProceduralAnimator,
    AnimationParameters,
    EmotionState,
    GazeMode,
    SaccadeParameters,
    BlinkParameters,
    PerlinNoise
)

from .state_machine import (
    StateMachine,
    State,
    SimpleState,
    CompositeState,
    ParallelState,
    StateContext,
    Transition,
    StateType,
    TransitionType
)

__all__ = [
    # Procedural animation
    'ProceduralAnimator',
    'AnimationParameters',
    'EmotionState',
    'GazeMode',
    'SaccadeParameters',
    'BlinkParameters',
    'PerlinNoise',

    # State machine
    'StateMachine',
    'State',
    'SimpleState',
    'CompositeState',
    'ParallelState',
    'StateContext',
    'Transition',
    'StateType',
    'TransitionType',
]

__version__ = '1.0.0'