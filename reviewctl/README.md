# reviewctl - Comprehensive Code Review Tool

**Core of the DevGov Sentinel Suite**

`reviewctl` combines automated pattern scanning with `blastradius` dependency analysis for risk-scored code review findings.

---

## Quick Start

```bash
# Basic scan (human-readable report to terminal)
reviewctl scan --workspace /project --format text

# Machine-readable scan (save to JSON)
reviewctl scan --workspace /project --output findings.json

# Comprehensive scan (with BlastRadius impact scoring)
reviewctl scan --workspace /project \
  --with-blast-radius \
  --blastradius-path /path/to/blastradius.py \
  --format text
```

---

## What It Does

1. **Scans code** for anti-patterns (bare exceptions, hardcoded secrets, debug prints)
2. **Analyzes dependencies** using BlastRadius to assess fix impact
3. **Calculates risk scores**: `(severity * 0.6) + (blast_radius * 0.4)`
4. **Prioritizes findings** by risk (fix high-impact issues first)

---

## Installation

```bash
# No installation needed - portable Python script
cd devgov/reviewctl

# Add to PATH or call directly
python reviewctl.py --help
```

**Requirements**: Python 3.10+, standard library only

---

## Configuration

### Custom Rules (YAML)

Create `.reviewctl/rules.yaml` in your project:

```yaml
name: "My Project Rules"

# Pattern configuration
patterns:
  bare_except:
    enabled: true
    severity: 7
    exceptions:
      # Don't flag X4 callback patterns
      - pattern: "xpcall.*function.*end"
        reason: "X4 UI API requirement"
      # Don't flag test files
      - file_pattern: "**/test_*.py"
        reason: "Tests can use bare except"

  hardcoded_secret:
    enabled: true
    severity: 10
    exceptions:
      # Allow test credentials
      - pattern: 'api_key\s*=\s*"test-'
        reason: "Test API keys are OK"

  debug_print:
    enabled: true
    severity: 3
    # No exceptions - always flag

# Paths to ignore
ignore_paths:
  - "**/node_modules/**"
  - "**/.venv/**"
  - "**/test_*.py"
```

### Rule Fields

- **`enabled`**: `true`/`false` - Enable this pattern check
- **`severity`**: `1-10` - How serious is this issue?
- **`exceptions`**: List of cases to NOT flag
  - **`pattern`**: Regex to match in code
  - **`file_pattern`**: Glob to match file paths
  - **`reason`**: Why this exception exists (for documentation)

---

## Usage Examples

### Example 1: X4 Lua Project

```yaml
# .reviewctl/x4_rules.yaml
name: "X4 Foundations Mod Rules"

patterns:
  bare_except:
    enabled: true
    severity: 7
    exceptions:
      - pattern: "xpcall"
        reason: "X4 API requirement"
      - file_pattern: "**/ui/**/*.lua"
        reason: "UI callbacks need bare except"
```

```bash
reviewctl scan --workspace . --rules .reviewctl/x4_rules.yaml
```

### Example 2: Django Project

```yaml
# .reviewctl/django_rules.yaml
name: "Django Project Rules"

patterns:
  bare_except:
    enabled: true
    severity: 7
    exceptions:
      - pattern: "except.*DoesNotExist"
        reason: "Django ORM pattern"
      - pattern: "except.*MultipleObjectsReturned"
        reason: "Django ORM pattern"
```

### Example 3: Strict Mode (No Exceptions)

```yaml
# .reviewctl/strict.yaml
name: "Strict Python Rules"

patterns:
  bare_except:
    enabled: true
    severity: 7
    # No exceptions - flag everything

  hardcoded_secret:
    enabled: true
    severity: 10
```

---

## Output Format

### JSON (Machine-Readable)

```json
{
  "findings": [
    {
      "id": "BARE-EXCEPT-001",
      "severity": 7,
      "category": "error_handling",
      "file": "bridge/http_server.py",
      "line": 151,
      "message": "Bare exception handler catches all exceptions",
      "blast_radius": {
        "score": 3,
        "risk_level": "LOW",
        "direct_count": 2,
        "transitive_count": 2,
        "percentage_affected": 4.71
      },
      "risk_score": 5.4,
      "fix_available": true,
      "fix_preview": "except Exception as e:"
    }
  ],
  "summary": {
    "total_findings": 20,
    "critical": 1,
    "high": 16,
    "medium": 0,
    "low": 3,
    "files_affected": 14
  }
}
```

### Text (Human-Readable)

```
============================================================
CODE REVIEW REPORT
============================================================
Total findings: 20
Files affected: 14

[BARE-EXCEPT-001] Risk: 5.4/10
  File: bridge/http_server.py:151
  Bare exception handler catches all exceptions
  Blast Radius: 3/10 (LOW)
```

### How to Read the Report

1.  **Top to Bottom**: Findings are sorted by **Risk Score**. The most dangerous issues are always at the top.
2.  **Risk Score**: A 0-10 score where >7.0 is critical. It considers how bad the bug is AND how many files it affects.
3.  **Blast Radius**: Tells you how many other files depend on the one being flagged.
4.  **Terminal vs File**: By default, the report prints to your screen. Use `--output report.txt` to save it.

---

## Risk Scoring

**Formula**: `risk_score = (severity * 0.6) + (blast_radius * 0.4)`

**Interpretation**:
- **7.0-10.0**: CRITICAL - High severity + high impact
- **5.0-6.9**: HIGH - Moderate severity or impact
- **3.0-4.9**: MEDIUM - Low severity or isolated
- **1.0-2.9**: LOW - Minor issues

**Example**:
- Hardcoded secret (severity 10) in test file (blast radius 2)
- Risk: `(10 * 0.6) + (2 * 0.4) = 6.8` (HIGH, not CRITICAL)
- **Decision**: Fix it, but not as urgent as it seems

---

## Built-in Patterns

### Python

| Pattern ID | Severity | Description |
|------------|----------|-------------|
| `BARE-EXCEPT` | 7 | `except:` catches KeyboardInterrupt |
| `SILENT-EXCEPT` | 6 | Exception caught but not logged |
| `DEBUG-PRINT` | 3 | Debug print in production code |
| `HARDCODED-SECRET` | 10 | Potential hardcoded credentials |
| `TODO-COMMENT` | 2 | TODO/FIXME/HACK comments |

---

## For AI Agents

### Deployment & Cohesion

`reviewctl` is designed to be deployed alongside `blastradius`. For the most cohesive results, specify the `--blastradius-path` to link them into the **Sentinel** workflow.

### Workflow Integration

```bash
# 1. Scan codebase
reviewctl scan --workspace . --with-blast-radius \
  --blastradius-path /path/to/blastradius.py \
  --output findings.json

# 2. Parse findings
cat findings.json | jq '.findings[] | select(.risk_score >= 7.0)'

# 3. Apply safe fixes (risk < 5.0)
cat findings.json | jq '.findings[] | select(.risk_score < 5.0 and .fix_available == true)'

# 4. Select tests for affected files
testimpact --findings findings.json --mode intelligent
```

### Decision Tree

```
For each finding:
  if risk_score >= 7.0:
    → Require human review
  elif risk_score >= 5.0:
    → Check test coverage first
  elif risk_score < 5.0 and fix_available:
    → Safe to auto-fix
  else:
    → Document for future work
```

---

## Integration with devgov

```
diagctl (find bugs)
  ↓
reviewctl (assess code quality + blast radius)
  ↓
testimpact (select tests)
  ↓
atc (authorize work)
```

---

## Command Reference

```bash
# Scan with all features
reviewctl scan \
  --workspace /project \
  --with-blast-radius \
  --blastradius-path /path/to/blastradius.py \
  --rules .reviewctl/rules.yaml \
  --min-risk 5.0 \
  --extensions py,js,lua \
  --format json \
  --output findings.json

# Options:
#   --workspace PATH          Project root directory (required)
#   --with-blast-radius       Include dependency analysis
#   --blastradius-path PATH   Path to blastradius.py
#   --rules PATH              Custom rules YAML file
#   --min-risk FLOAT          Minimum risk score to report
#   --extensions LIST         File extensions (comma-separated)
#   --format json|text        Output format
#   --output PATH             Output file (stdout if not specified)
```

---

## FAQ

### Q: Why is my hardcoded secret only risk 6.8?

**A**: Risk combines severity AND blast radius. A severity-10 issue in an isolated test file (blast radius 2) gets: `(10 * 0.6) + (2 * 0.4) = 6.8`. It's still important, but not as urgent as a severity-7 issue in a core file with blast radius 8.

### Q: How do I ignore false positives?

**A**: Add exceptions to your rules file:

```yaml
patterns:
  bare_except:
    exceptions:
      - pattern: "my_specific_pattern"
        reason: "This is intentional"
```

### Q: Can I add custom patterns?

**A**: Not yet - this is planned for v2. Current version has 5 built-in Python patterns.

### Q: Does it work with other languages?

**A**: Currently Python only. JavaScript/Lua support planned.

---

## Version

**reviewctl v1.1** (2026-01-21)

- ✅ Pattern scanning (5 Python patterns)
- ✅ BlastRadius integration
- ✅ Risk scoring (Severity + Impact)
- ✅ YAML rule configuration (Exceptions & Suppression)
- ✅ Portability fix (sys.executable)
- ✅ JSON/text output
- 🔄 Auto-fix (planned v1.2)
- 🔄 Custom patterns (planned v1.3)
- 🔄 JavaScript/Lua support (planned v2.0)

---

## License

Part of the devgov suite. Provided as-is for personal and commercial use.
