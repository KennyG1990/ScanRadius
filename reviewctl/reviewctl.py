#!/usr/bin/env python3
"""
reviewctl v1.1 - Comprehensive Code Review Tool with Rule Engine

Combines automated pattern scanning with BlastRadius dependency analysis
and YAML-based configurable rules for project-specific exceptions.
"""

import argparse
import json
import re
import subprocess
import sys
import fnmatch
import os
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
from enum import Enum

try:
    import yaml
except ImportError:
    print("Warning: PyYAML not installed. Rule engine disabled.", file=sys.stderr)
    print("Install with: pip install pyyaml", file=sys.stderr)
    yaml = None


class Severity(Enum):
    """Finding severity levels."""
    CRITICAL = 10
    HIGH = 7
    MEDIUM = 5
    LOW = 3
    INFO = 1


class Category(Enum):
    """Finding categories."""
    ERROR_HANDLING = "error_handling"
    SECURITY = "security"
    PERFORMANCE = "performance"
    CODE_QUALITY = "code_quality"
    OBSERVABILITY = "observability"


@dataclass
class Pattern:
    """Code pattern definition."""
    id: str
    regex: str
    severity: int
    category: str
    message: str
    fix_template: Optional[str] = None
    fix_confidence: float = 0.0


@dataclass
class BlastRadiusResult:
    """BlastRadius analysis result."""
    score: int
    risk_level: str
    direct_count: int
    transitive_count: int
    percentage_affected: float


@dataclass
class Finding:
    """Code review finding."""
    id: str
    severity: int
    category: str
    file: str
    line: int
    pattern: str
    message: str
    blast_radius: Optional[BlastRadiusResult] = None
    risk_score: float = 0.0
    fix_available: bool = False
    fix_preview: Optional[str] = None
    suppressed: bool = False
    suppression_reason: Optional[str] = None


# Python patterns
PYTHON_PATTERNS = [
    Pattern(
        id="BARE-EXCEPT",
        regex=r"^\s*except\s*:",
        severity=7,
        category=Category.ERROR_HANDLING.value,
        message="Bare exception handler catches all exceptions including KeyboardInterrupt",
        fix_template="except Exception as e:",
        fix_confidence=0.95
    ),
    Pattern(
        id="SILENT-EXCEPT",
        regex=r"except\s+\w+:\s*pass",
        severity=6,
        category=Category.OBSERVABILITY.value,
        message="Exception caught but not logged",
        fix_template="except {type} as e:\n    logger.warning(f'Error: {e}')",
        fix_confidence=0.80
    ),
    Pattern(
        id="DEBUG-PRINT",
        regex=r"print\(.*['\"].*DEBUG.*['\"]",
        severity=3,
        category=Category.CODE_QUALITY.value,
        message="Debug print statement in production code",
        fix_template="logger.debug(...)",
        fix_confidence=0.90
    ),
    Pattern(
        id="HARDCODED-SECRET",
        regex=r"(password|api_key|secret|token)\s*=\s*['\"][\w-]{8,}['\"]",
        severity=10,
        category=Category.SECURITY.value,
        message="Potential hardcoded secret detected",
        fix_template=None,
        fix_confidence=0.0
    ),
    Pattern(
        id="TODO-COMMENT",
        regex=r"#\s*(TODO|FIXME|HACK|XXX)",
        severity=2,
        category=Category.CODE_QUALITY.value,
        message="TODO/FIXME comment found",
        fix_template=None,
        fix_confidence=0.0
    ),
]


class RuleEngine:
    """Manages configurable rules from YAML files."""
    
    def __init__(self, rules_file: Optional[Path] = None):
        self.rules = {}
        self.enabled = False
        
        if yaml and rules_file and rules_file.exists():
            try:
                self.rules = yaml.safe_load(rules_file.read_text())
                self.enabled = True
                print(f"Loaded rules: {self.rules.get('name', 'Custom Rules')}", file=sys.stderr)
            except Exception as e:
                print(f"Warning: Failed to load rules file: {e}", file=sys.stderr)
    
    def should_flag(self, pattern_id: str, file_path: str, line_content: str, surrounding_lines: List[str]) -> tuple[bool, Optional[str]]:
        """
        Check if a pattern match should be flagged given context.
        
        Returns:
            (should_flag, suppression_reason)
        """
        # If no rules file, flag everything
        if not self.enabled:
            return True, None
        
        # Get pattern config
        patterns_config = self.rules.get('patterns', {})
        pattern_key = pattern_id.lower().replace('-', '_')
        pattern_config = patterns_config.get(pattern_key)
        
        # If pattern not configured or disabled, don't flag
        if not pattern_config:
            return True, None  # No config = use default behavior
        
        if not pattern_config.get('enabled', True):
            return False, "Pattern disabled in rules"
        
        # Check exceptions
        for exception in pattern_config.get('exceptions', []):
            matches, reason = self._matches_exception(exception, file_path, line_content, surrounding_lines)
            if matches:
                return False, reason  # Don't flag - it's an allowed exception
        
        return True, None  # Flag it
    
    def _matches_exception(self, exception: dict, file_path: str, line_content: str, surrounding_lines: List[str]) -> tuple[bool, str]:
        """Check if context matches an exception rule."""
        reason = exception.get('reason', 'Rule exception')
        
        # File pattern exception
        if 'file_pattern' in exception:
            if fnmatch.fnmatch(file_path, exception['file_pattern']):
                return True, reason
        
        # Code pattern exception
        if 'pattern' in exception:
            # Check line and surrounding context
            context = '\n'.join(surrounding_lines)
            if re.search(exception['pattern'], line_content) or re.search(exception['pattern'], context):
                return True, reason
        
        return False, ""
    
    def is_ignored_path(self, file_path: str) -> bool:
        """Check if file path should be completely ignored."""
        if not self.enabled:
            return False
        
        ignore_paths = self.rules.get('ignore_paths', [])
        for pattern in ignore_paths:
            if fnmatch.fnmatch(file_path, pattern):
                return True
        return False


class CodeScanner:
    """Scans code for patterns with rule engine support."""
    
    DEFAULT_IGNORE_DIRS = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache'}
    
    def __init__(self, workspace: Path, patterns: List[Pattern], rule_engine: Optional[RuleEngine] = None):
        self.workspace = workspace
        self.patterns = patterns
        self.rule_engine = rule_engine or RuleEngine()
        self.findings: List[Finding] = []
    
    def scan(self, extensions: List[str]) -> List[Finding]:
        """Scan workspace for patterns."""
        print(f"Scanning {self.workspace}...", file=sys.stderr)
        
        for ext in extensions:
            pattern = f"**/*.{ext}"
            for file_path in self.workspace.glob(pattern):
                # Ensure we use forward slashes for internal consistency if needed, 
                # but Path handles OS-specific slashes correctly.
                rel_path = file_path.relative_to(self.workspace).as_posix()
                
                # Check if path should be ignored by rule engine
                if self.rule_engine.is_ignored_path(rel_path):
                    continue
                
                # Skip common non-source directories using parts of the path
                if any(part in self.DEFAULT_IGNORE_DIRS for part in file_path.parts):
                    continue
                
                self._scan_file(file_path)
        
        print(f"Found {len(self.findings)} issues", file=sys.stderr)
        return self.findings
    
    def _scan_file(self, file_path: Path) -> None:
        """Scan a single file for patterns."""
        try:
            content = file_path.read_text(encoding='utf-8', errors='ignore')
            rel_path = file_path.relative_to(self.workspace).as_posix()
            lines = content.split('\n')
            
            for line_num, line in enumerate(lines, 1):
                for pattern in self.patterns:
                    if re.search(pattern.regex, line):
                        # Get surrounding context (5 lines before and after)
                        start = max(0, line_num - 6)
                        end = min(len(lines), line_num + 5)
                        surrounding = lines[start:end]
                        
                        # Check with rule engine
                        should_flag, suppression_reason = self.rule_engine.should_flag(
                            pattern.id, rel_path, line, surrounding
                        )
                        
                        finding = Finding(
                            id=f"{pattern.id}-{len(self.findings)+1:03d}",
                            severity=pattern.severity,
                            category=pattern.category,
                            file=rel_path,
                            line=line_num,
                            pattern=pattern.regex,
                            message=pattern.message,
                            fix_available=pattern.fix_template is not None,
                            fix_preview=pattern.fix_template,
                            suppressed=not should_flag,
                            suppression_reason=suppression_reason
                        )
                        
                        self.findings.append(finding)
        except Exception as e:
            print(f"Error scanning {file_path}: {e}", file=sys.stderr)


class BlastRadiusAnalyzer:
    """Integrates with blastradius tool."""
    
    def __init__(self, workspace: Path, blastradius_path: Path):
        self.workspace = workspace
        self.blastradius_path = blastradius_path
        self.cache: Dict[str, BlastRadiusResult] = {}
    
    def analyze(self, file: str) -> Optional[BlastRadiusResult]:
        """Run blastradius analysis on a file."""
        if file in self.cache:
            return self.cache[file]
        
        try:
            cmd = [
                sys.executable,
                str(self.blastradius_path),
                "--file", file,
                "--workspace", str(self.workspace),
                "--output", "json"
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0:
                data = json.loads(result.stdout)
                impact = data.get('impact_analysis', {})
                
                blast_result = BlastRadiusResult(
                    score=impact.get('score', 0),
                    risk_level=impact.get('risk_level', 'UNKNOWN'),
                    direct_count=data.get('blast_radius', {}).get('direct_count', 0),
                    transitive_count=data.get('blast_radius', {}).get('transitive_count', 0),
                    percentage_affected=impact.get('percentage_affected', 0.0)
                )
                
                self.cache[file] = blast_result
                return blast_result
        except Exception as e:
            print(f"BlastRadius analysis failed for {file}: {e}", file=sys.stderr)
        
        return None


class RiskScorer:
    """Calculates risk scores for findings."""
    
    @staticmethod
    def calculate(finding: Finding) -> float:
        """Calculate risk score: severity * 0.6 + blast_radius * 0.4"""
        severity_normalized = finding.severity / 10.0
        
        if finding.blast_radius:
            blast_normalized = finding.blast_radius.score / 10.0
        else:
            blast_normalized = 0.5  # Default to medium if unknown
        
        risk = (severity_normalized * 0.6) + (blast_normalized * 0.4)
        return round(risk * 10, 1)  # Scale back to 0-10


def main():
    parser = argparse.ArgumentParser(
        description="reviewctl v1.1 - Comprehensive code review tool with rule engine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  reviewctl scan --workspace /project --output findings.json
  reviewctl scan --workspace /project --rules .reviewctl/rules.yaml
  reviewctl scan --workspace /project --with-blast-radius --min-risk 7.0
        """
    )
    
    parser.add_argument("command", choices=["scan"], help="Command to run")
    parser.add_argument("--workspace", required=True, help="Project root directory")
    parser.add_argument("--output", help="Output file (JSON)")
    parser.add_argument("--rules", help="YAML rules file")
    parser.add_argument("--with-blast-radius", action="store_true", help="Include BlastRadius analysis")
    parser.add_argument("--blastradius-path", help="Path to blastradius.py")
    parser.add_argument("--min-risk", type=float, help="Minimum risk score to report")
    parser.add_argument("--extensions", default="py", help="File extensions to scan (comma-separated)")
    parser.add_argument("--format", default="json", choices=["json", "text"], help="Output format")
    parser.add_argument("--include-suppressed", action="store_true", help="Include suppressed findings in output")
    
    args = parser.parse_args()
    
    workspace = Path(args.workspace).resolve()
    if not workspace.exists():
        print(f"Error: Workspace not found: {workspace}", file=sys.stderr)
        sys.exit(2)
    
    # Load rules
    rule_engine = None
    if args.rules:
        rules_path = Path(args.rules)
        if not rules_path.exists():
            print(f"Error: Rules file not found: {rules_path}", file=sys.stderr)
            sys.exit(2)
        rule_engine = RuleEngine(rules_path)
    
    # Scan for patterns
    extensions = args.extensions.split(",")
    scanner = CodeScanner(workspace, PYTHON_PATTERNS, rule_engine)
    findings = scanner.scan(extensions)
    
    # Filter suppressed findings unless requested
    if not args.include_suppressed:
        original_count = len(findings)
        findings = [f for f in findings if not f.suppressed]
        suppressed_count = original_count - len(findings)
        if suppressed_count > 0:
            print(f"Suppressed {suppressed_count} findings based on rules", file=sys.stderr)
    
    # BlastRadius analysis
    if args.with_blast_radius:
        blastradius_path = None
        if args.blastradius_path:
            blastradius_path = Path(args.blastradius_path)
        else:
            # Intelligent Discovery: Look for blastradius.py in same dir or sibling
            script_dir = Path(__file__).parent
            candidates = [
                script_dir / "blastradius.py",
                script_dir / "../blastradius/blastradius.py"
            ]
            for candidate in candidates:
                if candidate.exists():
                    blastradius_path = candidate.resolve()
                    print(f"Auto-discovered BlastRadius at {blastradius_path}", file=sys.stderr)
                    break
        
        if not blastradius_path or not blastradius_path.exists():
            print("Error: BlastRadius not found. Specify --blastradius-path", file=sys.stderr)
            sys.exit(2)
        
        analyzer = BlastRadiusAnalyzer(workspace, blastradius_path)
        
        # Get unique files
        unique_files = set(f.file for f in findings)
        print(f"Analyzing blast radius for {len(unique_files)} files...", file=sys.stderr)
        
        for file in unique_files:
            blast_result = analyzer.analyze(file)
            # Attach to all findings in this file
            for finding in findings:
                if finding.file == file:
                    finding.blast_radius = blast_result
    
    # Calculate risk scores
    for finding in findings:
        finding.risk_score = RiskScorer.calculate(finding)
    
    # Filter by min risk
    if args.min_risk:
        findings = [f for f in findings if f.risk_score >= args.min_risk]
    
    # Sort by risk score (descending)
    findings.sort(key=lambda f: f.risk_score, reverse=True)
    
    # Output
    if args.format == "json":
        output_data = {
            "findings": [asdict(f) for f in findings],
            "summary": {
                "total_findings": len(findings),
                "critical": len([f for f in findings if f.severity >= 9]),
                "high": len([f for f in findings if 7 <= f.severity < 9]),
                "medium": len([f for f in findings if 4 <= f.severity < 7]),
                "low": len([f for f in findings if f.severity < 4]),
                "files_affected": len(set(f.file for f in findings))
            }
        }
        
        output_str = json.dumps(output_data, indent=2)
    else:
        # Text format
        lines = []
        lines.append(f"\n{'='*60}")
        lines.append(f"CODE REVIEW REPORT")
        lines.append(f"{'='*60}")
        lines.append(f"Total findings: {len(findings)}")
        lines.append(f"Files affected: {len(set(f.file for f in findings))}")
        lines.append("")
        
        for finding in findings[:20]:  # Limit to top 20
            lines.append(f"[{finding.id}] Risk: {finding.risk_score}/10")
            lines.append(f"  File: {finding.file}:{finding.line}")
            lines.append(f"  {finding.message}")
            if finding.blast_radius:
                lines.append(f"  Blast Radius: {finding.blast_radius.score}/10 ({finding.blast_radius.risk_level})")
            if finding.suppressed:
                lines.append(f"  [SUPPRESSED: {finding.suppression_reason}]")
            lines.append("")
        
        if len(findings) > 20:
            lines.append(f"... and {len(findings) - 20} more")
        
        output_str = '\n'.join(lines)
    
    if args.output:
        Path(args.output).write_text(output_str)
        print(f"Report written to {args.output}", file=sys.stderr)
    else:
        print(output_str)
    
    sys.exit(0)


if __name__ == "__main__":
    main()
