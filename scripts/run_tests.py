"""跑一遍完整测试并把输出与 JUnit XML 落进 evidence/（UTF-8、LF）。

用法（仓库根目录，先配好数据库）：
    python scripts/run_tests.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = REPO_ROOT / "evidence"
JUNIT = EVIDENCE / "junit-role-opportunity-manager.xml"
TESTS_TXT = EVIDENCE / "tests.txt"


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    command = [sys.executable, "-m", "pytest", f"--junitxml={JUNIT}"]
    completed = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = completed.stdout + ("\n" + completed.stderr if completed.stderr.strip() else "")
    TESTS_TXT.write_text(output, encoding="utf-8", newline="\n")
    tail = [line for line in output.splitlines() if line.strip()]
    print("\n".join(tail[-3:]))
    print(f"junit: {JUNIT}")
    print(f"tests: {TESTS_TXT}")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
