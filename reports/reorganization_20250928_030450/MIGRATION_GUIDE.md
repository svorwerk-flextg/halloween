# ChatterPi Migration Guide

Generated: 20250928_030450

## Overview

This guide helps you migrate from the legacy ChatterPi codebase to the modernized structure.

## Directory Changes

### Legacy Archive Structure
```
legacy_archive/
├── pi_eyes/          # Old Pi Eyes system
├── audio_reactive/   # Legacy audio processing
├── docs/            # Old documentation
└── misc/            # Other legacy files
```

### New Structure
```
chatterpi_ai/
├── audio/           # Modern audio processing
├── eyes/            # Modernized eye system
├── hardware/        # Hardware abstraction layer
├── core/            # Core orchestration
└── config/          # Centralized configuration
```

## Import Changes Required

### Before Migration
```python
from src.audio import AudioProcessor
from Pi_Eyes import EyeController
import config
```

### After Migration
```python
from chatterpi_ai.audio.processor import AudioProcessor
from chatterpi_ai.eyes.controller import EyeController
from chatterpi_ai.config import settings
```

## Common Migration Patterns

### 1. Audio Processing
- Old: `src/audio.py` → New: `chatterpi_ai/audio/processor.py`
- Old: `src/bandpassFilter.py` → New: `chatterpi_ai/audio/filters.py`
- Old: `src/ambient/` → New: `chatterpi_ai/audio/ambient/`

### 2. Eye Control System
- Old: `Pi_Eyes-Remote-UDP*/` → New: `chatterpi_ai/eyes/`
- Old: Direct GPIO access → New: HAL abstraction layer

### 3. Configuration
- Old: `src/config.ini` → New: `chatterpi_ai/config/settings.py`
- Old: INI files → New: Python dataclasses + environment variables

## Deprecated Functions

The following functions/classes are deprecated:

- `AudioProcessor` - Replace with: `chatterpi_ai.audio.processor.AudioProcessor`
- `BandpassFilter` - Replace with: `chatterpi_ai.audio.filters.BandpassFilter`
- `ambient_` - Replace with: `TBD`
- `servo_translate` - Replace with: `chatterpi_ai.hardware.servo_controller.translate`
- `EyeController` - Replace with: `chatterpi_ai.eyes.controller.EyeController`
- `PupilTracker` - Replace with: `TBD`
- `old_render` - Replace with: `TBD`
- `ambient_` - Replace with: `TBD`
- `ambient_` - Replace with: `TBD`
- `ambient_` - Replace with: `TBD`


## Step-by-Step Migration

1. **Backup Your Code**
   ```bash
   python scripts/reorganize_codebase.py --backup-only
   ```

2. **Run Migration Analysis**
   ```bash
   python scripts/reorganize_codebase.py --dry-run --verbose
   ```

3. **Review Reports**
   - Check `reports/reorganization_*/` for detailed changes
   - Review import changes and deprecated code

4. **Execute Migration**
   ```bash
   python scripts/reorganize_codebase.py --execute
   ```

5. **Update Your Code**
   - Update import statements as per the import changes report
   - Replace deprecated functions with modern equivalents
   - Test each module after changes

6. **Verify Migration**
   ```bash
   python -m pytest tests/
   ```

## Rollback Instructions

If you need to rollback:

1. Restore from backup:
   ```bash
   python scripts/reorganize_codebase.py --rollback <backup_timestamp>
   ```

2. Or manually restore from `backups/backup_<timestamp>/`

## Need Help?

- Check the reports in `reports/reorganization_*/`
- Review the modernized examples in `chatterpi_ai/examples/`
- See API documentation in `docs/api/`

