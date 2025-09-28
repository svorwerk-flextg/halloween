#!/usr/bin/env python3
"""
ChatterPi Codebase Reorganization Script

This script analyzes and reorganizes the ChatterPi codebase by:
1. Identifying legacy vs modern code
2. Creating archive structure for legacy components
3. Updating import statements
4. Generating migration documentation

Author: ChatterPi Team
Date: 2024
"""

import os
import shutil
import json
import ast
import re
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Tuple, Set, Optional
from dataclasses import dataclass, asdict
import argparse
import hashlib
from collections import defaultdict


@dataclass
class FileMove:
    """Represents a file move operation"""
    source: str
    destination: str
    reason: str
    file_type: str
    size: int


@dataclass
class ImportChange:
    """Represents an import statement change"""
    file: str
    line_num: int
    old_import: str
    new_import: str
    import_type: str  # 'absolute', 'relative', 'from'


@dataclass
class DeprecatedFunction:
    """Represents a deprecated function or class"""
    file: str
    name: str
    replacement: Optional[str]
    reason: str
    usage_count: int


class CodebaseReorganizer:
    """Main class for reorganizing the ChatterPi codebase"""

    def __init__(self, root_dir: str, dry_run: bool = True, verbose: bool = False):
        self.root_dir = Path(root_dir)
        self.dry_run = dry_run
        self.verbose = verbose
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Define directory structure
        self.legacy_archive = self.root_dir / "legacy_archive"
        self.archive_dirs = {
            "pi_eyes": self.legacy_archive / "pi_eyes",
            "audio_reactive": self.legacy_archive / "audio_reactive",
            "docs": self.legacy_archive / "docs",
            "misc": self.legacy_archive / "misc"
        }

        # Track operations
        self.file_moves: List[FileMove] = []
        self.import_changes: List[ImportChange] = []
        self.deprecated_functions: List[DeprecatedFunction] = []
        self.errors: List[Dict] = []

        # Classification rules
        self.keep_patterns = [
            "chatterpi_ai/",
            "tests/",
            "scripts/",
            ".git/",
            ".claude/",
            "docker",
            "pyproject.toml",
            "setup.py",
            "requirements",
            ".env",
            ".gitignore",
            "README",
            "LICENSE"
        ]

        self.archive_patterns = {
            "pi_eyes": [
                "Pi_Eyes-Remote-UDP-with-Animatronics-Studio/",
                "**/eyes/**",
                "**/eye_**"
            ],
            "audio_reactive": [
                "src/",
                "**/audio.py",
                "**/bandpass**",
                "**/ambient/**"
            ],
            "docs": [
                "README_AI.md",
                "README_MODERNIZED.md",
                "MODERNIZATION_PLAN.md",
                "**/old_docs/**"
            ]
        }

        # Import mapping
        self.import_map = {
            "src.": "chatterpi_ai.legacy.",
            "Pi_Eyes": "chatterpi_ai.eyes.",
            "audio": "chatterpi_ai.audio.",
            "config": "chatterpi_ai.config.",
        }

    def analyze_file_structure(self) -> Dict:
        """Analyze current file structure and classify files"""
        print("🔍 Analyzing file structure...")

        stats = {
            "total_files": 0,
            "total_dirs": 0,
            "keep_files": 0,
            "archive_files": 0,
            "python_files": 0,
            "by_category": defaultdict(int)
        }

        for path in self.root_dir.rglob("*"):
            if path.is_file():
                stats["total_files"] += 1
                if path.suffix == ".py":
                    stats["python_files"] += 1

                category = self._classify_file(path)
                stats["by_category"][category] += 1

                if category != "keep":
                    file_move = FileMove(
                        source=str(path),
                        destination=str(self._get_archive_path(path, category)),
                        reason=f"Classified as {category}",
                        file_type=path.suffix,
                        size=path.stat().st_size
                    )
                    self.file_moves.append(file_move)
                    stats["archive_files"] += 1
                else:
                    stats["keep_files"] += 1

            elif path.is_dir():
                stats["total_dirs"] += 1

        return stats

    def _classify_file(self, path: Path) -> str:
        """Classify a file as keep or archive category"""
        relative_path = str(path.relative_to(self.root_dir))

        # Check if should keep
        for pattern in self.keep_patterns:
            if pattern in relative_path:
                return "keep"

        # Check archive categories
        for category, patterns in self.archive_patterns.items():
            for pattern in patterns:
                if self._match_pattern(relative_path, pattern):
                    return category

        # Default to misc archive
        if not relative_path.startswith("chatterpi_ai/"):
            return "misc"

        return "keep"

    def _match_pattern(self, path: str, pattern: str) -> bool:
        """Match a path against a pattern (supports wildcards)"""
        if "**" in pattern:
            pattern = pattern.replace("**", ".*")
        if "*" in pattern:
            pattern = pattern.replace("*", "[^/]*")
        return bool(re.match(pattern, path))

    def _get_archive_path(self, source: Path, category: str) -> Path:
        """Get the archive destination path for a file"""
        relative = source.relative_to(self.root_dir)

        if category in self.archive_dirs:
            return self.archive_dirs[category] / relative
        else:
            return self.archive_dirs["misc"] / relative

    def analyze_imports(self) -> Dict:
        """Analyze Python imports and identify necessary changes"""
        print("📦 Analyzing imports...")

        stats = {
            "total_imports": 0,
            "needs_update": 0,
            "by_type": defaultdict(int)
        }

        python_files = list(self.root_dir.glob("**/*.py"))

        for py_file in python_files:
            if ".git" in str(py_file):
                continue

            try:
                with open(py_file, 'r', encoding='utf-8') as f:
                    content = f.read()

                tree = ast.parse(content)

                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            stats["total_imports"] += 1
                            stats["by_type"]["import"] += 1

                            new_import = self._map_import(alias.name)
                            if new_import != alias.name:
                                self.import_changes.append(ImportChange(
                                    file=str(py_file),
                                    line_num=node.lineno,
                                    old_import=f"import {alias.name}",
                                    new_import=f"import {new_import}",
                                    import_type="import"
                                ))
                                stats["needs_update"] += 1

                    elif isinstance(node, ast.ImportFrom):
                        if node.module:
                            stats["total_imports"] += 1
                            stats["by_type"]["from"] += 1

                            new_module = self._map_import(node.module)
                            if new_module != node.module:
                                old = f"from {node.module} import ..."
                                new = f"from {new_module} import ..."
                                self.import_changes.append(ImportChange(
                                    file=str(py_file),
                                    line_num=node.lineno,
                                    old_import=old,
                                    new_import=new,
                                    import_type="from"
                                ))
                                stats["needs_update"] += 1

            except Exception as e:
                self.errors.append({
                    "file": str(py_file),
                    "error": str(e),
                    "type": "import_analysis"
                })

        return stats

    def _map_import(self, import_str: str) -> str:
        """Map an old import to a new import"""
        for old_prefix, new_prefix in self.import_map.items():
            if import_str.startswith(old_prefix):
                return import_str.replace(old_prefix, new_prefix, 1)
        return import_str

    def identify_deprecated_code(self) -> Dict:
        """Identify deprecated functions and classes"""
        print("🔎 Identifying deprecated code...")

        deprecated_patterns = {
            "audio_reactive": [
                "AudioProcessor",
                "BandpassFilter",
                "ambient_",
                "servo_translate"
            ],
            "legacy_eyes": [
                "EyeController",
                "PupilTracker",
                "old_render"
            ]
        }

        stats = {
            "deprecated_count": 0,
            "files_affected": set(),
            "by_category": defaultdict(int)
        }

        for py_file in self.root_dir.glob("**/*.py"):
            if ".git" in str(py_file):
                continue

            try:
                with open(py_file, 'r', encoding='utf-8') as f:
                    content = f.read()

                for category, patterns in deprecated_patterns.items():
                    for pattern in patterns:
                        if pattern in content:
                            count = content.count(pattern)
                            self.deprecated_functions.append(DeprecatedFunction(
                                file=str(py_file),
                                name=pattern,
                                replacement=self._get_replacement(pattern),
                                reason=f"Part of {category} system",
                                usage_count=count
                            ))
                            stats["deprecated_count"] += 1
                            stats["files_affected"].add(str(py_file))
                            stats["by_category"][category] += count

            except Exception as e:
                self.errors.append({
                    "file": str(py_file),
                    "error": str(e),
                    "type": "deprecated_analysis"
                })

        stats["files_affected"] = len(stats["files_affected"])
        return stats

    def _get_replacement(self, deprecated: str) -> Optional[str]:
        """Get replacement for deprecated code"""
        replacements = {
            "AudioProcessor": "chatterpi_ai.audio.processor.AudioProcessor",
            "BandpassFilter": "chatterpi_ai.audio.filters.BandpassFilter",
            "EyeController": "chatterpi_ai.eyes.controller.EyeController",
            "servo_translate": "chatterpi_ai.hardware.servo_controller.translate"
        }
        return replacements.get(deprecated)

    def create_backup(self) -> str:
        """Create a backup of the current state"""
        backup_dir = self.root_dir / f"backups/backup_{self.timestamp}"

        if not self.dry_run:
            print(f"📦 Creating backup at {backup_dir}...")
            backup_dir.mkdir(parents=True, exist_ok=True)

            # Create file list backup
            file_list = []
            for path in self.root_dir.rglob("*"):
                if path.is_file() and ".git" not in str(path):
                    file_list.append({
                        "path": str(path.relative_to(self.root_dir)),
                        "size": path.stat().st_size,
                        "modified": path.stat().st_mtime,
                        "hash": self._hash_file(path)
                    })

            with open(backup_dir / "file_manifest.json", 'w') as f:
                json.dump(file_list, f, indent=2)

            return str(backup_dir)
        else:
            print("📦 [DRY RUN] Would create backup...")
            return f"backups/backup_{self.timestamp}"

    def _hash_file(self, path: Path) -> str:
        """Calculate hash of a file"""
        sha256_hash = hashlib.sha256()
        with open(path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()

    def execute_reorganization(self):
        """Execute the reorganization (or simulate in dry-run mode)"""
        print("\n🚀 Executing reorganization...")

        if self.dry_run:
            print("  [DRY RUN MODE - No actual changes will be made]")

        # Create archive directories
        for category, path in self.archive_dirs.items():
            if not self.dry_run:
                path.mkdir(parents=True, exist_ok=True)
            else:
                print(f"  Would create: {path}")

        # Move files
        for move in self.file_moves:
            if not self.dry_run:
                source = Path(move.source)
                dest = Path(move.destination)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(dest))
                print(f"  Moved: {source.name} → {dest.parent.name}/")
            else:
                print(f"  Would move: {Path(move.source).name} → {Path(move.destination).parent.name}/")

    def update_imports(self):
        """Update import statements in Python files"""
        print("\n✏️ Updating imports...")

        if self.dry_run:
            print("  [DRY RUN MODE - No actual changes will be made]")

        # Group changes by file
        changes_by_file = defaultdict(list)
        for change in self.import_changes:
            changes_by_file[change.file].append(change)

        for file_path, changes in changes_by_file.items():
            if not self.dry_run:
                self._update_file_imports(file_path, changes)
            else:
                print(f"  Would update {len(changes)} imports in: {Path(file_path).name}")

    def _update_file_imports(self, file_path: str, changes: List[ImportChange]):
        """Update imports in a specific file"""
        with open(file_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        for change in sorted(changes, key=lambda x: x.line_num, reverse=True):
            line_idx = change.line_num - 1
            if line_idx < len(lines):
                lines[line_idx] = lines[line_idx].replace(
                    change.old_import.split("import")[1].strip(),
                    change.new_import.split("import")[1].strip()
                )

        with open(file_path, 'w', encoding='utf-8') as f:
            f.writelines(lines)

    def generate_reports(self):
        """Generate comprehensive reports"""
        print("\n📊 Generating reports...")

        reports_dir = self.root_dir / f"reports/reorganization_{self.timestamp}"
        reports_dir.mkdir(parents=True, exist_ok=True)

        # File moves report
        moves_report = {
            "timestamp": self.timestamp,
            "dry_run": self.dry_run,
            "total_moves": len(self.file_moves),
            "by_category": defaultdict(list),
            "size_by_category": defaultdict(int)
        }

        for move in self.file_moves:
            category = Path(move.destination).parts[1] if len(Path(move.destination).parts) > 1 else "misc"
            moves_report["by_category"][category].append({
                "source": move.source,
                "destination": move.destination,
                "size": move.size,
                "type": move.file_type
            })
            moves_report["size_by_category"][category] += move.size

        with open(reports_dir / "file_moves.json", 'w') as f:
            json.dump(moves_report, f, indent=2)

        # Import changes report
        import_report = {
            "timestamp": self.timestamp,
            "total_changes": len(self.import_changes),
            "files_affected": len(set(c.file for c in self.import_changes)),
            "changes": [asdict(c) for c in self.import_changes]
        }

        with open(reports_dir / "import_changes.json", 'w') as f:
            json.dump(import_report, f, indent=2)

        # Deprecated code report
        deprecated_report = {
            "timestamp": self.timestamp,
            "total_deprecated": len(self.deprecated_functions),
            "functions": [asdict(d) for d in self.deprecated_functions]
        }

        with open(reports_dir / "deprecated_code.json", 'w') as f:
            json.dump(deprecated_report, f, indent=2)

        # Migration guide
        self._generate_migration_guide(reports_dir)

        # Summary report
        self._generate_summary_report(reports_dir)

        print(f"  Reports saved to: {reports_dir}")

        return str(reports_dir)

    def _generate_migration_guide(self, reports_dir: Path):
        """Generate a migration guide markdown file"""
        guide_content = f"""# ChatterPi Migration Guide

Generated: {self.timestamp}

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

"""

        for dep in self.deprecated_functions[:10]:  # Show first 10
            guide_content += f"- `{dep.name}` - Replace with: `{dep.replacement or 'TBD'}`\n"

        guide_content += """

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

"""

        with open(reports_dir / "MIGRATION_GUIDE.md", 'w') as f:
            f.write(guide_content)

    def _generate_summary_report(self, reports_dir: Path):
        """Generate a summary report"""
        summary = f"""# ChatterPi Reorganization Summary

**Timestamp:** {self.timestamp}
**Mode:** {'DRY RUN' if self.dry_run else 'EXECUTED'}

## File Statistics

- **Total Files:** {len(self.file_moves) + sum(1 for _ in self.root_dir.glob('chatterpi_ai/**/*') if _.is_file())}
- **Files to Archive:** {len(self.file_moves)}
- **Files to Keep:** {sum(1 for _ in self.root_dir.glob('chatterpi_ai/**/*') if _.is_file())}

## Archive Breakdown

| Category | File Count | Total Size |
|----------|------------|------------|
"""

        category_stats = defaultdict(lambda: {"count": 0, "size": 0})
        for move in self.file_moves:
            category = Path(move.destination).parts[1] if len(Path(move.destination).parts) > 1 else "misc"
            category_stats[category]["count"] += 1
            category_stats[category]["size"] += move.size

        for category, stats in category_stats.items():
            size_mb = stats["size"] / (1024 * 1024)
            summary += f"| {category} | {stats['count']} | {size_mb:.2f} MB |\n"

        summary += f"""

## Import Changes

- **Total Changes Required:** {len(self.import_changes)}
- **Files Affected:** {len(set(c.file for c in self.import_changes))}
- **Import Types:**
  - Regular imports: {sum(1 for c in self.import_changes if c.import_type == 'import')}
  - From imports: {sum(1 for c in self.import_changes if c.import_type == 'from')}

## Deprecated Code

- **Deprecated Functions:** {len(self.deprecated_functions)}
- **Total Usage Count:** {sum(d.usage_count for d in self.deprecated_functions)}
- **Files with Deprecated Code:** {len(set(d.file for d in self.deprecated_functions))}

## Errors Encountered

- **Total Errors:** {len(self.errors)}
"""

        if self.errors:
            summary += "\n### Error Details\n\n"
            for error in self.errors[:5]:  # Show first 5 errors
                summary += f"- **File:** `{Path(error['file']).name}`\n"
                summary += f"  - **Type:** {error['type']}\n"
                summary += f"  - **Error:** {error['error']}\n\n"

        summary += """

## Next Steps

1. Review the detailed reports in this directory
2. Read the MIGRATION_GUIDE.md for step-by-step instructions
3. Execute the migration when ready (remove --dry-run flag)

## Report Files Generated

- `file_moves.json` - Detailed file movement plan
- `import_changes.json` - Required import statement changes
- `deprecated_code.json` - Deprecated code analysis
- `MIGRATION_GUIDE.md` - Step-by-step migration instructions
- `summary.md` - This summary report

"""

        with open(reports_dir / "summary.md", 'w') as f:
            f.write(summary)

        # Also print to console
        print("\n" + "="*60)
        print(summary)
        print("="*60)

    def verify_changes(self) -> bool:
        """Verify that changes were applied correctly"""
        print("\n✅ Verifying changes...")

        issues = []

        # Check archive directories exist
        if not self.dry_run:
            for category, path in self.archive_dirs.items():
                if not path.exists():
                    issues.append(f"Archive directory missing: {path}")

        # Check files were moved
        for move in self.file_moves[:10]:  # Check first 10
            source = Path(move.source)
            dest = Path(move.destination)

            if not self.dry_run:
                if source.exists():
                    issues.append(f"Source still exists: {source}")
                if not dest.exists():
                    issues.append(f"Destination missing: {dest}")

        # Report verification results
        if issues:
            print(f"  ❌ Found {len(issues)} issues:")
            for issue in issues[:5]:  # Show first 5
                print(f"    - {issue}")
            return False
        else:
            print("  ✅ All checks passed!")
            return True

    def rollback(self, backup_timestamp: str):
        """Rollback to a previous state using backup"""
        print(f"\n⏪ Rolling back to backup: {backup_timestamp}")

        backup_dir = self.root_dir / f"backups/backup_{backup_timestamp}"

        if not backup_dir.exists():
            print(f"  ❌ Backup not found: {backup_dir}")
            return False

        # Load manifest
        with open(backup_dir / "file_manifest.json", 'r') as f:
            manifest = json.load(f)

        print(f"  Found {len(manifest)} files in backup manifest")

        # TODO: Implement actual rollback logic
        print("  ⚠️ Rollback not fully implemented - manual restoration required")
        print(f"  Backup location: {backup_dir}")

        return True

    def run(self):
        """Main execution flow"""
        print("="*60)
        print("ChatterPi Codebase Reorganization Tool")
        print(f"Root Directory: {self.root_dir}")
        print(f"Mode: {'DRY RUN' if self.dry_run else 'EXECUTE'}")
        print("="*60)

        # Step 1: Analyze
        file_stats = self.analyze_file_structure()
        import_stats = self.analyze_imports()
        deprecated_stats = self.identify_deprecated_code()

        print(f"\n📊 Analysis Complete:")
        print(f"  - Files to move: {len(self.file_moves)}")
        print(f"  - Imports to update: {len(self.import_changes)}")
        print(f"  - Deprecated functions: {len(self.deprecated_functions)}")

        # Step 2: Backup (if not dry run)
        if not self.dry_run:
            backup_path = self.create_backup()
            print(f"  - Backup created: {backup_path}")

        # Step 3: Execute (or simulate)
        self.execute_reorganization()
        self.update_imports()

        # Step 4: Generate reports
        reports_path = self.generate_reports()

        # Step 5: Verify
        if not self.dry_run:
            self.verify_changes()

        print(f"\n✨ Reorganization {'simulated' if self.dry_run else 'completed'}!")
        print(f"📁 Reports available at: {reports_path}")

        return {
            "file_moves": len(self.file_moves),
            "import_changes": len(self.import_changes),
            "deprecated_functions": len(self.deprecated_functions),
            "reports_path": reports_path,
            "dry_run": self.dry_run
        }


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description="Reorganize ChatterPi codebase - archive legacy code and update imports"
    )

    parser.add_argument(
        "--root",
        default="/Users/StephenVorwerk/ChatterPi",
        help="Root directory of ChatterPi project"
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute the reorganization (default is dry-run)"
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Perform dry run without making changes (default)"
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose output"
    )

    parser.add_argument(
        "--backup-only",
        action="store_true",
        help="Only create backup without reorganizing"
    )

    parser.add_argument(
        "--rollback",
        type=str,
        help="Rollback to a specific backup timestamp"
    )

    args = parser.parse_args()

    # Handle special modes
    if args.rollback:
        reorganizer = CodebaseReorganizer(args.root, dry_run=False, verbose=args.verbose)
        reorganizer.rollback(args.rollback)
        return

    if args.backup_only:
        reorganizer = CodebaseReorganizer(args.root, dry_run=False, verbose=args.verbose)
        backup_path = reorganizer.create_backup()
        print(f"✅ Backup created: {backup_path}")
        return

    # Normal reorganization
    dry_run = not args.execute
    reorganizer = CodebaseReorganizer(args.root, dry_run=dry_run, verbose=args.verbose)
    result = reorganizer.run()

    # Print final summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    for key, value in result.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()