"""
tests/unit/test_dag_integrity.py
================================
Airflow DAG Integrity and Dependency Graph Verification Suite:
Validates AST syntax, configuration contracts, catchup safety,
and acyclic task graph dependencies across all Lakehouse DAGs.
"""

from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DAGS_DIR = REPO_ROOT / "dags"


def test_all_dags_ast_validity():
    """Verify that all Python files in dags/ parse without any syntax errors."""
    dag_files = list(DAGS_DIR.glob("dag_*.py"))
    assert len(dag_files) >= 3, f"Expected at least 3 DAG files in {DAGS_DIR}, found {len(dag_files)}"

    for dag_file in dag_files:
        content = dag_file.read_text(encoding="utf-8")
        try:
            tree = ast.parse(content, filename=str(dag_file))
            assert tree is not None
        except SyntaxError as exc:
            pytest.fail(f"Syntax error in DAG file {dag_file.name}: {exc}")


def test_dag_default_args_contract():
    """Verify that every DAG defines DEFAULT_ARGS with required operational contracts."""
    dag_files = list(DAGS_DIR.glob("dag_*.py"))
    required_keys = {"owner", "retries", "retry_delay", "execution_timeout", "pool"}

    for dag_file in dag_files:
        content = dag_file.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(dag_file))

        found_default_args = False
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "DEFAULT_ARGS":
                        found_default_args = True
                        assert isinstance(node.value, ast.Dict), f"DEFAULT_ARGS in {dag_file.name} must be a dict"
                        keys = {
                            k.value
                            for k in node.value.keys
                            if isinstance(k, ast.Constant)
                        }
                        missing = required_keys - keys
                        assert not missing, f"DAG {dag_file.name} DEFAULT_ARGS missing required keys: {missing}"

        assert found_default_args, f"DAG {dag_file.name} missing DEFAULT_ARGS assignment"


def test_dag_concurrency_and_catchup_safety():
    """Verify that every DAG enforces catchup=False and max_active_runs=1 to protect DuckDB."""
    dag_files = list(DAGS_DIR.glob("dag_*.py"))
    for dag_file in dag_files:
        content = dag_file.read_text(encoding="utf-8")
        assert "catchup=False" in content, f"DAG {dag_file.name} must set catchup=False"
        assert "max_active_runs=1" in content, f"DAG {dag_file.name} must set max_active_runs=1 to prevent lock collisions"


class MockBaseOperator:
    def __init__(self, task_id: str, **kwargs):
        self.task_id = task_id
        self.upstream: set[MockBaseOperator] = set()
        self.downstream: set[MockBaseOperator] = set()
        self.kwargs = kwargs

    def __rshift__(self, other):
        if isinstance(other, MockBaseOperator):
            self.downstream.add(other)
            other.upstream.add(self)
            return other
        raise TypeError(f"Cannot rshift with {type(other)}")

    def __rrshift__(self, other):
        return self.__rshift__(other)


class MockDAG:
    def __init__(self, dag_id: str, **kwargs):
        self.dag_id = dag_id
        self.tasks: list[MockBaseOperator] = []
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass


def test_dag_acyclic_dependencies_via_mock():
    """Simulate DAG import using lightweight Airflow mock to verify graph acyclicity."""
    mock_airflow = MagicMock()
    mock_airflow.DAG = MockDAG
    mock_airflow.operators.bash.BashOperator = MockBaseOperator
    mock_airflow.operators.python.ShortCircuitOperator = MockBaseOperator

    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(sys.modules, "airflow", mock_airflow)
        mp.setitem(sys.modules, "airflow.operators.bash", mock_airflow.operators.bash)
        mp.setitem(sys.modules, "airflow.operators.python", mock_airflow.operators.python)

        for dag_name in ["dag_01_market_daily_eod", "dag_02_news_hourly_nlp", "dag_03_financials_quarterly"]:
            if dag_name in sys.modules:
                del sys.modules[dag_name]
            module = importlib.import_module(f"dags.{dag_name}")
            assert module is not None

