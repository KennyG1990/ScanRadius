# blastradius - Dependency Impact Analyzer

**Part of the devgov suite**

`blastradius` analyzes your codebase to find out exactly what breaks when you change a file. It builds a full dependency graph (imports) and tracks transitive dependencies through BFS traversal.

---

## Quick Start

```bash
# Track impact of a specific line or range (Auto-detects symbol)
python blastradius.py --file logic.py --line-range 113:116 --workspace .

# Track references to a specific symbol (manual)
python blastradius.py --file utils.py --symbol calculate_tax --workspace .
```

---

## What It Does

1. **Builds Graph**: Scans all source files for import/require statements.
2. **BFS Traversal**: Finds every file that directly or indirectly depends on the target file.
3. **Impact Scoring**: Calculates a 1-10 "Blast Radius" score based on the percentage of the project affected.
4. **Symbol Tracking**: Finds where specific functions or classes are referenced in the dependency chain.

---

## Language Support

| Language | Patterns Supported |
|----------|-------------------|
| **Python** | `import x`, `from x import y`, relative imports |
| **JavaScript** | `import`, `require`, `export` |
| **Lua** | `require("x")` |

---

## Impact Scoring (1-10)

The tool assigns a **Blast Radius Score** to help prioritize code reviews and testing:

| Score | Level | Description |
|-------|-------|-------------|
| **10** | CRITICAL | >50% of project affected |
| **8-9** | HIGH | 20-50% of project affected |
| **6-7** | ELEVATED | 10-20% of project affected |
| **4-5** | MODERATE | 5-10% of project affected or 5+ files |
| **2-3** | LOW | <5% of project or 1-2 files |
| **1** | MINIMAL | Isolated file (no dependents) |

### How to Read the Results

1.  **Direct vs Transitive**: "Direct" files import your file. "Transitive" files import the files that import your file. `blastradius` tracks the whole chain.
2.  **Impact Score**: Higher = more dangerous to change.
3.  **Terminal Output**: If you don't use `--output json`, the tool prints a tree-like report to your terminal for quick reading.

---

## Integration with reviewctl

`blastradius` is the engine behind `reviewctl`. When you run a code review scan, `reviewctl` calls `blastradius` for every finding to calculate a **context-aware Risk Score**.

**Example**:
- A "bare except" in a file with **Blast Radius 8** is much riskier than one in a file with **Blast Radius 2**.

---

## For AI Agents

### Why Use This?
Use `blastradius` BEFORE making changes to:
1. **Identify Side Effects**: See which modular systems might break.
2. **Scope Testing**: Know which tests MUST be run (the transitive dependencies).
3. **Draft Work Orders**: Use impact scores to justify risk in ATC work orders.

### Example Workflow
```bash
# 1. Check impact of proposed fix
python blastradius.py --file core/db.py --workspace . --output json | jq '.impact_analysis.score'

# 2. If score > 7, increase verification requirements
# 3. List affected files for test selection
python blastradius.py --file core/db.py --workspace . --output json | jq '.blast_radius.transitive[]'
```

---

## Command Reference

```bash
python blastradius.py [options]

Options:
  --file PATH         File to analyze (required)
  --workspace PATH    Project root directory (required)
  --symbol NAME       Optional symbol (function/class) to track
  --output json|text  Output format (default: text)
  --extensions LIST   Comma-separated extensions (default: py,js,jsx,ts,tsx,lua)
  --max-depth INT     Maximum dependency depth (default: 10)
  --line-range START[:END] Granular line impact (auto-detects symbol)
```

---

## Version
**blastradius v2.1** (2026-01-21)
- **Line-level granularity**: Auto-detect symbols from line ranges.
- **Python AST Support**: Precision symbol extraction via `ast`.
- **Regex Fallback**: Granular support for JS and Lua.
- **Transitive tracking**: Full impact chain analysis.

---

## License
Part of the devgov suite. Provided as-is for personal and commercial use.
