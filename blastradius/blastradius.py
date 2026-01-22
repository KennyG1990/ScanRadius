#!/usr/bin/env python3
"""
BlastRadius - Dependency impact analyzer with transitive dependency tracking
Shows what breaks when you change code by analyzing import chains
"""

import argparse
import json
import re
import sys
import ast
from collections import defaultdict, deque
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional


# Language-specific import patterns
IMPORT_PATTERNS = {
    'python': [
        r'^import\s+(\S+)',
        r'^from\s+(\S+)\s+import',
    ],
    'javascript': [
        r'import\s+.*\s+from\s+["\']([^"\']+)["\']',
        r'require\(["\']([^"\']+)["\']\)',
    ],
    'lua': [
        r'require\s*\(?["\']([^"\']+)["\']\)?',
    ],
}


class SymbolExtractor:
    """Extracts function or class names from a given line range in a file."""

    @staticmethod
    def extract(file_path: Path, line_start: int, line_end: int) -> Optional[str]:
        """Auto-detect symbol (function/class) based on file extension."""
        ext = file_path.suffix.lstrip('.')
        if ext == 'py':
            return SymbolExtractor._extract_python(file_path, line_start, line_end)
        else:
            return SymbolExtractor._extract_regex(file_path, line_start, line_end)

    @staticmethod
    def _extract_python(file_path: Path, line_start: int, line_end: int) -> Optional[str]:
        """Use AST to find the enclosing function or class in Python."""
        try:
            tree = ast.parse(file_path.read_text(encoding='utf-8', errors='ignore'))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    # Check if the line range overlaps with this node
                    if hasattr(node, 'lineno') and hasattr(node, 'end_lineno'):
                        if node.lineno <= line_start <= node.end_lineno:
                            return node.name
        except Exception:
            pass
        return None

    @staticmethod
    def _extract_regex(file_path: Path, line_start: int, line_end: int) -> Optional[str]:
        """Fall back to regex for non-Python languages."""
        try:
            lines = file_path.read_text(encoding='utf-8', errors='ignore').splitlines()
            # Scan upwards from line_start to find the nearest declaration
            patterns = [
                r'(?:function|class)\s+([\w\.]+)',  # Generic function/class
                r'([\w\.]+)\s*[:=]\s*function',   # Lua/JS assignment
            ]
            
            for i in range(line_start - 1, -1, -1):
                line = lines[i].strip()
                for pattern in patterns:
                    match = re.search(pattern, line)
                    if match:
                        return match.group(1)
        except Exception:
            pass
        return None


class DependencyGraph:
    """Builds and queries a dependency graph from source files."""

    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.graph: Dict[str, Set[str]] = defaultdict(set)  # file -> files it imports
        self.reverse: Dict[str, Set[str]] = defaultdict(set)  # file -> files that import it
        self.files: Set[str] = set()

    def build(self, extensions: List[str]) -> None:
        """Build dependency graph by parsing imports from all files."""
        print(f"Building dependency graph...", file=sys.stderr)

        for ext in extensions:
            pattern = f"**/*.{ext}"
            for file_path in self.workspace.glob(pattern):
                # Skip common non-source directories
                if any(part in {'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache'} for part in file_path.parts):
                    continue

                rel_path = file_path.relative_to(self.workspace).as_posix()
                self.files.add(rel_path)

                imports = self._parse_imports(file_path, ext)
                for imported_file in imports:
                    self.graph[rel_path].add(imported_file)
                    self.reverse[imported_file].add(rel_path)

        print(f"Graph built: {len(self.files)} files, {sum(len(deps) for deps in self.graph.values())} edges", file=sys.stderr)

    def _parse_imports(self, file_path: Path, extension: str) -> Set[str]:
        """Parse import statements from a file."""
        imports = set()

        # Determine language
        lang_map = {
            'py': 'python',
            'js': 'javascript',
            'jsx': 'javascript',
            'ts': 'javascript',
            'tsx': 'javascript',
            'lua': 'lua',
        }

        language = lang_map.get(extension)
        if not language:
            return imports

        patterns = IMPORT_PATTERNS.get(language, [])

        try:
            content = file_path.read_text(encoding='utf-8', errors='ignore')
            for line in content.split('\n'):
                line = line.strip()
                for pattern in patterns:
                    match = re.search(pattern, line)
                    if match:
                        module_name = match.group(1)
                        # Resolve module to file path
                        resolved = self._resolve_module(module_name, file_path, extension)
                        if resolved:
                            imports.add(resolved)
        except Exception:
            pass

        return imports

    def _resolve_module(self, module_name: str, from_file: Path, extension: str) -> Optional[str]:
        """Resolve module name to relative file path."""
        # Handle relative imports
        if module_name.startswith('.'):
            # Relative to current file's directory
            base_dir = from_file.parent
            # Count leading dots
            dots = len(module_name) - len(module_name.lstrip('.'))
            for _ in range(dots - 1):
                base_dir = base_dir.parent
            module_path = module_name.lstrip('.')
            target = base_dir / module_path.replace('.', '/')
        else:
            # Absolute import from workspace root
            target = self.workspace / module_name.replace('.', '/')

        # Try various extensions
        for ext in ['py', 'js', 'jsx', 'ts', 'tsx', 'lua', extension]:
            candidate = target.with_suffix(f'.{ext}')
            if candidate.exists() and candidate.is_relative_to(self.workspace):
                return candidate.relative_to(self.workspace).as_posix()

        # Try as directory with __init__.py or index.js
        for init_file in ['__init__.py', 'index.js', 'index.ts']:
            candidate = target / init_file
            if candidate.exists() and candidate.is_relative_to(self.workspace):
                return candidate.relative_to(self.workspace).as_posix()

        return None

    def find_blast_radius(self, file: str, max_depth: int = 10) -> Dict[str, List[str]]:
        """Find all files that transitively depend on the given file using BFS."""
        direct = list(self.reverse.get(file, set()))
        transitive = []
        visited = {file}
        queue = deque([(f, 1) for f in direct])

        while queue:
            current, depth = queue.popleft()
            if current in visited or depth > max_depth:
                continue

            visited.add(current)
            transitive.append(current)

            # Add dependents of current file
            for dependent in self.reverse.get(current, set()):
                if dependent not in visited:
                    queue.append((dependent, depth + 1))

        return {
            'direct': direct,
            'transitive': transitive
        }

    def find_symbol_references(self, symbol: str, extensions: List[str]) -> List[Dict]:
        """Find references to a symbol across files."""
        references = []

        for ext in extensions:
            pattern = f"**/*.{ext}"
            for file_path in self.workspace.glob(pattern):
                # Skip non-source directories
                if any(part in {'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache'} for part in file_path.parts):
                    continue

                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    for line_num, line in enumerate(content.split('\n'), 1):
                        if symbol in line:
                            # Basic context filtering - must be called or imported
                            if any(ctx in line for ctx in ['(', 'import', 'from', 'require', '=']):
                                rel_path = file_path.relative_to(self.workspace).as_posix()
                                references.append({
                                    'file': rel_path,
                                    'line': line_num,
                                    'context': line.strip()[:100]
                                })
                except Exception:
                    pass

        return references


def calculate_impact_score(direct_count: int, transitive_count: int, total_files: int) -> Tuple[int, str]:
    """Calculate impact score from 1-10 and risk level."""
    total_affected = direct_count + transitive_count

    if total_files == 0:
        return 1, "MINIMAL"

    percentage = (total_affected / total_files) * 100

    if percentage >= 50:
        return 10, "CRITICAL"
    elif percentage >= 30:
        return 9, "VERY HIGH"
    elif percentage >= 20:
        return 8, "HIGH"
    elif percentage >= 10:
        return 7, "ELEVATED"
    elif percentage >= 5:
        return 5, "MODERATE"
    elif total_affected >= 5:
        return 4, "LOW-MODERATE"
    elif total_affected >= 2:
        return 3, "LOW"
    else:
        return 2, "MINIMAL"


def format_output(
    file: str,
    symbol: Optional[str],
    blast_radius: Dict[str, List[str]],
    references: List[Dict],
    total_files: int,
    output_format: str
) -> str:
    """Format the blast radius analysis output."""

    direct = blast_radius['direct']
    transitive = blast_radius['transitive']
    impact_score, risk_level = calculate_impact_score(len(direct), len(transitive), total_files)

    if output_format == 'json':
        return json.dumps({
            'file': file,
            'symbol': symbol,
            'blast_radius': {
                'direct': direct,
                'direct_count': len(direct),
                'transitive': transitive,
                'transitive_count': len(transitive),
                'total_affected': len(direct) + len(transitive)
            },
            'symbol_references': references,
            'impact_analysis': {
                'score': impact_score,
                'risk_level': risk_level,
                'total_files_in_project': total_files,
                'percentage_affected': round((len(direct) + len(transitive)) / total_files * 100, 2) if total_files else 0
            }
        }, indent=2)

    else:  # text format
        output = []
        output.append(f"\n{'='*60}")
        output.append(f"BLAST RADIUS ANALYSIS")
        output.append(f"{'='*60}")
        output.append(f"File: {file}")
        if symbol:
            output.append(f"Symbol: {symbol}")
        output.append("")

        output.append(f"IMPACT SCORE: {impact_score}/10 ({risk_level})")
        output.append(f"Total files affected: {len(direct) + len(transitive)} / {total_files}")
        output.append("")

        output.append(f"DIRECT DEPENDENCIES ({len(direct)} files):")
        if direct:
            for dep in direct[:10]:  # Limit display
                output.append(f"  ├─ {dep}")
            if len(direct) > 10:
                output.append(f"  └─ ... and {len(direct) - 10} more")
        else:
            output.append("  (none)")
        output.append("")

        output.append(f"TRANSITIVE DEPENDENCIES ({len(transitive)} files):")
        if transitive:
            for dep in transitive[:10]:  # Limit display
                output.append(f"  ├─ {dep}")
            if len(transitive) > 10:
                output.append(f"  └─ ... and {len(transitive) - 10} more")
        else:
            output.append("  (none)")

        if symbol and references:
            output.append("")
            output.append(f"SYMBOL REFERENCES ({len(references)} locations):")
            for ref in references[:5]:  # Limit display
                output.append(f"  {ref['file']}:{ref['line']}")
                output.append(f"    {ref['context']}")
            if len(references) > 5:
                output.append(f"  ... and {len(references) - 5} more")

        output.append(f"\n{'='*60}\n")

        return '\n'.join(output)


def main():
    parser = argparse.ArgumentParser(
        description="BlastRadius - Dependency impact analyzer with transitive tracking",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  blastradius --file billing.py --workspace /project
  blastradius --file billing.py --symbol calculateTax --workspace /project
  blastradius --file api/routes.js --workspace . --output json
        """
    )
    parser.add_argument("--file", required=True, help="File to analyze")
    parser.add_argument("--symbol", help="Optional symbol (function/class) to track")
    parser.add_argument("--workspace", required=True, help="Project root directory")
    parser.add_argument("--output", default="text", choices=["json", "text"], help="Output format")
    parser.add_argument("--extensions", default="py,js,jsx,ts,tsx,lua", help="File extensions to analyze")
    parser.add_argument("--max-depth", type=int, default=10, help="Maximum dependency depth to traverse")
    parser.add_argument("--line-range", help="Granular line range impact (START[:END])")

    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    file_path = args.file
    extensions = args.extensions.split(",")

    # Validation
    if not workspace.exists():
        print(f"Error: Workspace not found: {workspace}", file=sys.stderr)
        sys.exit(2)

    full_file_path = workspace / file_path
    if not full_file_path.exists():
        print(f"Error: File not found: {full_file_path}", file=sys.stderr)
        sys.exit(2)

    # Build dependency graph
    graph = DependencyGraph(workspace)
    graph.build(extensions)

    # Find blast radius
    blast_radius = graph.find_blast_radius(file_path, args.max_depth)

    # Automatic symbol detection from line range
    symbol = args.symbol
    if args.line_range and not symbol:
        try:
            parts = args.line_range.split(':')
            start = int(parts[0])
            end = int(parts[1]) if len(parts) > 1 else start
            detected = SymbolExtractor.extract(full_file_path, start, end)
            if detected:
                print(f"Auto-detected symbol '{detected}' from line range {args.line_range}", file=sys.stderr)
                symbol = detected
        except ValueError:
            print(f"Error: Invalid line-range format '{args.line_range}'. Use START or START:END", file=sys.stderr)

    # Find symbol references if symbol provided or detected
    references = []
    if symbol:
        references = graph.find_symbol_references(symbol, extensions)

    # Format and output
    output = format_output(
        file_path,
        symbol,
        blast_radius,
        references,
        len(graph.files),
        args.output
    )

    print(output)
    sys.exit(0)


if __name__ == "__main__":
    main()
