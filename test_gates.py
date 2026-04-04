#!/usr/bin/env python3
"""Test all gates are registered correctly."""

import sys
sys.path.insert(0, '/Users/yp1017/claude-auto-dev')

from gates import GateRunner

config = {
    "gates": {
        "test": {"enabled": True, "command": "echo test", "fail_action": "block"},
        "lint": {"enabled": True, "command": "echo lint", "fail_action": "block"},
        "type_check": {"enabled": True, "command": "echo type", "fail_action": "block"},
        "format": {"enabled": True, "command": "echo format", "fail_action": "block"},
        "coverage": {"enabled": True, "command": "echo coverage", "fail_action": "block", "min_coverage": 80.0},
        "security": {"enabled": True, "command": "echo security", "fail_action": "block"},
        "scope": {"enabled": True, "max_files": 20, "max_lines": 500, "fail_action": "block"},
        "todo": {"enabled": True, "patterns": ["TODO"], "exclude": ["*.md"], "fail_action": "block"},
        "complexity": {"enabled": True, "max_complexity": 10, "fail_action": "warn"},
        "duplication": {"enabled": True, "min_lines": 6, "fail_action": "warn"},
        "dead_code": {"enabled": True, "fail_action": "warn"},
        "dependencies": {"enabled": True, "fail_action": "block"},
        "file_permissions": {"enabled": True, "blocked_patterns": [".git/"], "fail_action": "block"},
        "debug_code": {"enabled": True, "patterns": ["print"], "exclude": ["test_"], "fail_action": "block"},
        "hardcoding": {"enabled": True, "suspicious_patterns": ["password"], "fail_action": "block"},
        "core_files": {"enabled": True, "protected_files": ["__init__.py"], "fail_action": "warn"},
        "documentation": {"enabled": True, "doc_files": ["README.md"], "fail_action": "warn"},
        "exception_handling": {"enabled": True, "broad_patterns": ["except:"], "fail_action": "warn"},
        "performance": {"enabled": True, "nesting_threshold": 5, "fail_action": "warn"},
        "naming": {"enabled": True, "bad_names": ["var1"], "fail_action": "warn"},
        "coverage_delta": {"enabled": True, "min_delta_coverage": 80.0, "fail_action": "block"},
        "model_consistency": {"enabled": True, "history_dir": ".claude/model_history", "max_diff_ratio": 0.5, "fail_action": "warn"},
        "commit": {"enabled": True, "pattern": ".+", "fail_action": "block"},
        "pr": {"enabled": True, "title_pattern": ".+", "require_body": True, "fail_action": "block"},
    }
}

runner = GateRunner(config)

print(f"Registered gates: {len(runner.gates)}")
print()

for i, gate in enumerate(runner.gates, 1):
    print(f"{i:2d}. {gate.name}")

if len(runner.gates) == 24:
    print("\n✅ All 24 gates registered successfully!")
else:
    print(f"\n❌ Expected 24 gates, got {len(runner.gates)}")
