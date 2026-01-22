import os
import subprocess
import json
from pathlib import Path

def setup_test_files():
    workspace = Path("test_granularity_workspace")
    workspace.mkdir(exist_ok=True)
    
    # Create a "dependency" file
    dep_file = workspace / "logic.py"
    dep_file.write_text("""
def important_function(x):
    return x * 2

def cleanup():
    print("Cleanup done")
""", encoding='utf-8')

    # Create a "consumer" file
    consumer_file = workspace / "main.py"
    consumer_file.write_text("""
from logic import important_function

def run():
    result = important_function(5)
    print(result)

if __name__ == "__main__":
    run()
""", encoding='utf-8')

    return workspace

def run_test(workspace):
    blastradius_py = Path("C:/Users/Moshi/Dev/AI SANDBOX/R&D/devgov/blastradius/blastradius.py")
    
    # Test 1: Specify a line inside 'important_function'
    print("\nTest 1: Auto-detecting 'important_function' from line 3...")
    cmd = [
        "python", str(blastradius_py),
        "--file", "logic.py",
        "--line-range", "3",
        "--workspace", str(workspace.resolve()),
        "--output", "json"
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"FAILED: {result.stderr}")
        return

    data = json.loads(result.stdout)
    symbol = data.get('symbol')
    print(f"  Detected Symbol: {symbol}")
    
    references = data.get('symbol_references', [])
    print(f"  Found {len(references)} references:")
    for ref in references:
        print(f"    - {ref['file']}:{ref['line']}: {ref['context']}")

    if symbol == "important_function" and any(r['file'] == "main.py" for r in references):
        print("  SUCCESS!")
    else:
        print("  FAILURE: Symbol not detected or reference not found.")

def cleanup(workspace):
    import shutil
    shutil.rmtree(workspace)

if __name__ == "__main__":
    ws = setup_test_files()
    try:
        run_test(ws)
    finally:
        cleanup(ws)
