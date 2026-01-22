# DevGov Sentinel - Code Safety & Impact Suite

**Sentinel** is a cohesive deployment of `reviewctl` and `blastradius` from the **devgov** suite. It provides a defensive layer for any codebase by scoring code changes based on both their **severity** (anti-patterns) and their **impact** (dependency depth).

---

## Components

1.  **[reviewctl](../reviewctl/)**: The "Brains" - scans for patterns and calculates risk.
2.  **[blastradius](../blastradius/)**: The "Scanner" - builds dependency graphs and assesses impact.

---

## Deployment

To deploy Sentinel, ensure both tool directories are in the same parent folder (standard in `devgov`).

### Portable Setup (Recommended)
Add a simple alias or batch file to your project or system path:

**Windows (sentinel.cmd)**:
```batch
@echo off
python "C:\path\to\devgov\reviewctl\reviewctl.py" %*
```

---

## Cohesive Usage

The most powerful way to use Sentinel is to run a "Review Audit". This combines standard linting with deep dependency analysis.

### Standard Review Audit
```bash
python reviewctl.py scan \
  --workspace /path/to/project \
  --rules /path/to/rules.yaml \
  --with-blast-radius \
  --blastradius-path ../blastradius/blastradius.py \
  --output findings.json
```

### Why this is cohesive:
- **reviewctl** identifies a `TODO` comment or a `bare except`.
- **blastradius** immediately checks if that file is imported by **1 file** or **50 files**.
- **Result**: You get a **Risk Score** that tells you exactly how much effort should go into fixing it.

---

## For AI Agents: Deployment Checklist

When an AI agent "deploys" these tools to a new environment, they should:

1.  **Check Dependencies**: Ensure `pyyaml` is installed if using rules (`pip install pyyaml`).
2.  **Locate Tools**: Confirm relative paths between `reviewctl` and `blastradius`.
3.  **Run Smoke Test**:
    ```bash
    python reviewctl.py scan --workspace . --min-risk 0.1
    ```
4.  **Parse JSON Output**: Sentinel is optimized for `jq` processing.

---

## Conclusion

**DevGov Sentinel** turns manual code review into a quantifiable data science problem. It ensures that high-impact files are guarded with higher standards, while isolated files are allowed more flexibility.

Powered by the **devgov** suite.
