---
name: gates
description: "Auto-detect, setup, and validate quality gates (25 checks) for the current project. Triggers on: gates check, quality gates, setup gates, validate gates, run gates, check quality."
user-invocable: true
---

# Quality Gates - Auto-Detect, Setup & Validate

Manage a **25-gate quality system** for AI-assisted development. Covers: test, lint, type check, format, coverage, security, scope, TODO detection, debug code, hardcoded secrets, naming, exception handling, performance, and more.

---

## Flow

Follow these steps **in order**. Do NOT skip steps.

### Step 1: Locate Plugin Resources

The plugin bundles resources at `plugin/gates/gates.py` and `plugin/gates/default_config.yaml`. Find the plugin install directory:

```bash
GATES_RESOURCE=$(find ~/.claude/plugins/cache -path "*/plugin/gates/gates.py" -print -quit 2>/dev/null)
if [ -n "$GATES_RESOURCE" ]; then
    PLUGIN_DIR=$(dirname "$GATES_RESOURCE")
    echo "Found: $PLUGIN_DIR"
else
    echo "NOT_FOUND"
fi
```

If NOT_FOUND, fall back to searching this repo itself (for development):
```bash
PLUGIN_DIR="$(cd "$(dirname "$0")/../../plugin/gates" && pwd)"
```

The `PLUGIN_DIR` now contains `gates.py` and `default_config.yaml`.

### Step 2: Detect Current State

Check the current project (working directory):

```bash
test -f .claude/gates/config.yaml && echo "CONFIGURED" || echo "NOT_CONFIGURED"
test -f .claude/gates/gates.py && echo "HAS_MODULE" || echo "NO_MODULE"
```

- If `CONFIGURED` + `HAS_MODULE` → go to **Step 4: Validate**
- If `NOT_CONFIGURED` → go to **Step 3: Setup**
- If only config exists (no module) → still go to **Step 3: Setup**

### Step 3: Setup

#### 3.1 Create directory

```bash
mkdir -p .claude/gates
```

#### 3.2 Copy bundled resources

```bash
cp "${PLUGIN_DIR}/gates.py" .claude/gates/gates.py
cp "${PLUGIN_DIR}/default_config.yaml" .claude/gates/config.yaml
```

#### 3.3 Auto-detect project type and customize config

Detect the project type by checking for characteristic files:

- **Python** (`requirements.txt`, `pyproject.toml`, `setup.py`, `Pipfile`):
  Enable `test`: `python3 -m pytest tests/ -x -q`
  Enable `lint`: `python3 -m pylint . --disable=C0116,C0115,C0114,R0903,W0212,R0801 --score=n`
  Enable `type_check`: `python3 -m mypy . --ignore-missing-imports`
  Enable `format`: `python3 -m black --check .`
  Enable `import_validation`
  Enable `coverage`: `python3 -m coverage run -m pytest tests/ -q && python3 -m coverage report`

- **Node.js** (`package.json`):
  Enable `test`: `npm test`
  Enable `lint`: `npx eslint .`
  Enable `format`: `npx prettier --check .`
  Enable `dependencies`

- **Go** (`go.mod`):
  Enable `test`: `go test ./...`
  Enable `lint`: `golangci-lint run`

- **Generic**: Keep command-based gates disabled, all static analysis gates stay enabled.

Use Edit tool to modify `.claude/gates/config.yaml` to enable the relevant gates with correct commands.

Report to user:
- Detected project type
- Which gates were enabled
- Config location: `.claude/gates/config.yaml`

### Step 4: Validate

#### 4.1 Verify files exist

```bash
ls -la .claude/gates/gates.py .claude/gates/config.yaml
```

#### 4.2 Verify module loads

```bash
cd .claude/gates && python3 -c "from gates import GateRunner; print('Module OK')" && cd -
```

If this fails, the module is corrupted. Re-run Step 3.

#### 4.3 Verify config and count gates

```bash
cd .claude/gates && python3 -c "
import yaml, sys
sys.path.insert(0, '.')
from gates import GateRunner
with open('config.yaml') as f:
    config = yaml.safe_load(f)
runner = GateRunner(config)
enabled = sum(1 for g in runner.gates if g.config.enabled)
disabled = len(runner.gates) - enabled
print(f'Total: {len(runner.gates)} gates ({enabled} enabled, {disabled} disabled)')
for g in runner.gates:
    status = 'ON' if g.config.enabled else 'OFF'
    print(f'  [{status}] {g.name} ({g.config.fail_action})')
" && cd -
```

#### 4.4 Report validation results

Show a clean summary table to the user:

```
Quality Gates Status
====================
Project: <type>
Config:  .claude/gates/config.yaml
Module:  .claude/gates/gates.py

Gates:
  [ON]  scope            block
  [ON]  todo             block
  [ON]  debug_code       block
  [ON]  hardcoding       block
  [OFF] test             block
  ...

Total: 25 gates (12 enabled, 13 disabled)
```

If all checks pass: "Quality gates are ready. Use `/gates run` to execute all gates."

### Step 5: Run Gates (only if user explicitly asks `/gates run`)

Execute all enabled gates:

```bash
python3 -c "
import sys, os
sys.path.insert(0, '.claude/gates')
os.chdir('$PWD')
from gates import GateRunner
import yaml

with open('.claude/gates/config.yaml') as f:
    config = yaml.safe_load(f)

runner = GateRunner(config)
results = runner.run_all('.')

print()
print('='*50)
print('  Quality Gates Report')
print('='*50)

passed = failed = skipped = warned = 0
for r in results:
    icon = {'pass': '✅', 'fail': '❌', 'warn': '⚠️', 'skipped': '⏭️'}.get(r.status.value, '?')
    line = f'  {icon} {r.name}: {r.status.value}'
    if r.status.value == 'fail' and r.error:
        line += f' — {r.error[:100]}'
    print(line)
    if r.status.value == 'pass': passed += 1
    elif r.status.value == 'fail': failed += 1
    elif r.status.value == 'warn': warned += 1
    else: skipped += 1

print()
print(f'  Passed: {passed} | Failed: {failed} | Warnings: {warned} | Skipped: {skipped}')
if runner.should_block_pr(results):
    print('  ❌ BLOCKING: gates with fail_action=block have failed')
else:
    print('  ✅ All blocking gates passed')
print('='*50)
"
```

Report results with actionable advice for any failures.

---

## Error Handling

- **python3 not found**: "Python 3 is required. Install from python.org."
- **PyYAML missing**: "Run: `pip3 install pyyaml`"
- **config.yaml malformed**: "Config is invalid. Use `/gates setup` to regenerate."
- **gates.py import fails**: "Module corrupted. Use `/gates setup` to reinstall."

---

## Commands Summary

| Command | Action |
|---------|--------|
| `/gates` or `/gates check` | Detect state, setup if needed, then validate |
| `/gates setup` | Force (re)setup regardless of current state |
| `/gates validate` | Validate existing installation |
| `/gates run` | Run all enabled gates and report results |
