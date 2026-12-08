"""Mutation testing: the tests of core.py must kill 100 % of its mutants.

mutmut runs in a throwaway directory, so no `mutants/` folder is ever left in
the repository. A surviving mutant is a line no test really checks: exit 1,
with the diff of each survivor.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = """[tool.mutmut]
paths_to_mutate = ["core.py"]
pytest_add_cli_args_test_selection = ["tests/test_core.py"]

[tool.pytest.ini_options]
pythonpath = ["."]
addopts = "-q -p no:cacheprovider"
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        shutil.copy(ROOT / "core.py", d)
        (d / "tests").mkdir()
        for name in ("__init__.py", "fixtures.py", "test_core.py"):
            shutil.copy(ROOT / "tests" / name, d / "tests")
        (d / "pyproject.toml").write_text(PYPROJECT)
        mutmut = [sys.executable, "-m", "mutmut"]
        subprocess.run([*mutmut, "run", "--max-children", "8"], cwd=d, capture_output=True, check=False)
        res = subprocess.run([*mutmut, "results", "--all", "true"], cwd=d, capture_output=True, text=True, check=False)
        lines = [x.strip() for x in res.stdout.splitlines() if ":" in x]
        survivors = [x for x in lines if not x.endswith(": killed")]
        print(f"core.py: {len(lines) - len(survivors)}/{len(lines)} mutants killed")
        for s in survivors:
            diff = subprocess.run(
                [*mutmut, "show", s.split(":")[0]], cwd=d, capture_output=True, text=True, check=False
            )
            print(f"  SURVIVOR {s}\n{diff.stdout}")
        sys.exit(0 if lines and not survivors else 1)


if __name__ == "__main__":
    main()
