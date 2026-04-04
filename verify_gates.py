#!/usr/bin/env python3
"""Verify all 24 gates are registered."""

import yaml
from gates import GateRunner

# Load config
with open("config.yaml") as f:
    config = yaml.safe_load(f)

# Initialize GateRunner
runner = GateRunner(config)

# Expected gates
expected_gates = [
    "test", "lint", "type_check", "format", "coverage", "security",
    "scope", "todo", "complexity", "duplication", "dead_code", "dependencies",
    "file_permissions", "debug_code", "hardcoding", "core_files", "documentation",
    "exception_handling", "performance", "naming", "coverage_delta", "model_consistency",
    "commit", "pr"
]

actual_gates = [gate.name for gate in runner.gates]

print(f"Expected gates: {len(expected_gates)}")
print(f"Actual gates: {len(actual_gates)}")
print()

print("Registered gates:")
for i, gate in enumerate(actual_gates, 1):
    status = "✅" if gate in expected_gates else "❌"
    print(f"{status} {i:2d}. {gate}")

print()
missing = set(expected_gates) - set(actual_gates)
extra = set(actual_gates) - set(expected_gates)

if missing:
    print(f"Missing gates: {missing}")
if extra:
    print(f"Extra gates: {extra}")

if not missing and not extra:
    print("✅ All 24 gates registered correctly!")
