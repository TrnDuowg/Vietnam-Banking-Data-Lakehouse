"""Safe AST Formula Sandbox & Bounded Grid Evaluator (Scenario 3 Engineer Studio).

Security & Computational Invariants:
- Zero ``eval()`` or ``exec()`` usage: evaluates an explicit validated AST whitelist.
- Forbids ``ast.Pow``, attributes, subscripts, dunders, imports, and comprehensions.
- Enforces AST ``depth <= 8``, ``nodes <= 64``, rolling ``2 <= window <= 250``,
  parameter grid combinations ``<= 64``, and wall-clock deadline ``<= 2.0s``.
"""

from __future__ import annotations

import ast
from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from itertools import product
import time
from typing import Any

import numpy as np
import pandas as pd

from .backtest_engine import run_causal_backtest
from .schools._primitives import EPS, atr, crossover, dema, ema, hma, rsi, safe_div, sma, tema, wma
from .statistics import compute_cscv_pbo, compute_hac_raw_pvalues, run_hansen_spa_test


MAX_AST_DEPTH = 8
MAX_AST_NODES = 64
MAX_GRID_COMBINATIONS = 64
MIN_WINDOW = 2
MAX_WINDOW = 250
DEFAULT_TIMEOUT_SECONDS = 2.0


class FormulaValidationError(ValueError):
    """Raised when a user formula violates AST safety, syntax, window, or grid bounds."""


class FormulaTimeoutError(TimeoutError):
    """Raised when sandbox formula evaluation exceeds the strict wall-clock budget."""


ALLOWED_SERIES_NAMES = frozenset({"open", "high", "low", "close", "volume", "vwap"})
ALLOWED_FUNCTIONS = frozenset(
    {
        "sma",
        "ema",
        "wma",
        "dema",
        "tema",
        "hma",
        "rsi",
        "roc",
        "atr",
        "bb_upper",
        "bb_lower",
        "bb_mid",
        "rolling_max",
        "rolling_min",
        "rolling_std",
        "zscore",
        "shift",
        "abs",
        "min",
        "max",
        "cross_above",
        "cross_below",
        "clip",
        "pct_change",
    }
)
WINDOWED_FUNCTIONS = frozenset(
    {"sma", "ema", "wma", "dema", "tema", "hma", "rsi", "roc", "atr", "bb_upper", "bb_lower", "bb_mid", "rolling_max", "rolling_min", "rolling_std", "zscore", "shift", "pct_change"}
)

ALLOWED_AST_TYPES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.UAdd,
    ast.USub,
    ast.Not,
    ast.And,
    ast.Or,
    ast.Gt,
    ast.GtE,
    ast.Lt,
    ast.LtE,
    ast.Eq,
    ast.NotEq,
)


def _validate_ast(node: ast.AST, allowed_param_names: frozenset[str], depth: int = 1) -> int:
    """Recursively validate AST safety, depth, node budget, and whitelisted tokens."""
    if depth > MAX_AST_DEPTH:
        raise FormulaValidationError(f"AST depth {depth} exceeds maximum {MAX_AST_DEPTH}")
    if not isinstance(node, ALLOWED_AST_TYPES):
        raise FormulaValidationError(f"Forbidden expression syntax node: {type(node).__name__}")

    count = 1
    if isinstance(node, ast.Name):
        if node.id.startswith("_"):
            raise FormulaValidationError(f"Forbidden private identifier '{node.id}'")
        if (
            node.id not in ALLOWED_SERIES_NAMES
            and node.id not in ALLOWED_FUNCTIONS
            and node.id not in allowed_param_names
        ):
            raise FormulaValidationError(f"Unknown identifier '{node.id}'")
    elif isinstance(node, ast.Constant):
        if not isinstance(node.value, (int, float, bool)):
            raise FormulaValidationError(f"Forbidden literal type: {type(node.value).__name__}")
    elif isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_FUNCTIONS:
            raise FormulaValidationError("Only approved causal indicator functions may be called")
        if node.keywords:
            raise FormulaValidationError("Keyword arguments are disabled in DSL calls")
        fn_name = node.func.id
        if fn_name in WINDOWED_FUNCTIONS:
            w_idx = 0 if fn_name == "atr" else (1 if len(node.args) >= 2 else -1)
            if 0 <= w_idx < len(node.args):
                w_node = node.args[w_idx]
                static_val: float | None = None
                if isinstance(w_node, ast.Constant) and isinstance(w_node.value, (int, float)):
                    static_val = float(w_node.value)
                elif isinstance(w_node, ast.UnaryOp) and isinstance(w_node.op, ast.USub) and isinstance(w_node.operand, ast.Constant):
                    static_val = -float(w_node.operand.value)  # type: ignore[arg-type]
                if static_val is not None:
                    if fn_name == "shift":
                        if static_val < 0 or static_val > MAX_WINDOW:
                            raise FormulaValidationError(f"Causal shift lag {int(static_val)} must be in [0, {MAX_WINDOW}]")
                    elif static_val < MIN_WINDOW or static_val > MAX_WINDOW:
                        raise FormulaValidationError(f"Window {int(static_val)} must be in [{MIN_WINDOW}, {MAX_WINDOW}]")

    for child in ast.iter_child_nodes(node):
        count += _validate_ast(child, allowed_param_names, depth=depth + 1)
    if count > MAX_AST_NODES:
        raise FormulaValidationError(f"AST node count {count} exceeds maximum {MAX_AST_NODES}")
    return count


def validate_formula_and_grid(
    formula_expr: str,
    param_grid_spec: dict[str, list[int | float]] | None = None,
) -> tuple[ast.Expression, list[dict[str, float | int]]]:
    """Parse and validate formula AST plus bounded parameter combinations (``<= 64``)."""
    expr = formula_expr.strip()
    if not expr or len(expr) > 512:
        raise FormulaValidationError("Formula expression must be non-empty and <= 512 chars")

    param_grid_spec = param_grid_spec or {}
    if len(param_grid_spec) > 12:
        raise FormulaValidationError("Parameter grid exceeds maximum 12 parameters")
    if param_grid_spec:
        keys = sorted(param_grid_spec.keys())
        total_combos = 1
        for k in keys:
            vals = param_grid_spec[k]
            if not vals:
                raise FormulaValidationError(f"Parameter '{k}' grid list cannot be empty")
            total_combos *= len(vals)
            if total_combos > MAX_GRID_COMBINATIONS:
                raise FormulaValidationError(
                    f"Parameter grid exceeds maximum {MAX_GRID_COMBINATIONS} combinations"
                )
        for pname, vals in param_grid_spec.items():
            if not pname.isidentifier() or pname.startswith("_") or pname in ALLOWED_SERIES_NAMES or pname in ALLOWED_FUNCTIONS:
                raise FormulaValidationError(f"Invalid parameter name '{pname}'")
            for v in vals:
                if not isinstance(v, (int, float)) or isinstance(v, bool) or not np.isfinite(float(v)):
                    raise FormulaValidationError(f"Parameter '{pname}' contains invalid value")
        grid_combos = [dict(zip(keys, combo)) for combo in product(*(param_grid_spec[k] for k in keys))]
    else:
        grid_combos = [{}]

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise FormulaValidationError(f"Formula syntax error: {exc.msg}") from exc

    _validate_ast(tree, frozenset(param_grid_spec.keys()))
    return tree, grid_combos


def _coerce_scalar(val: Any, arg_name: str = "parameter") -> float:
    if isinstance(val, (pd.Series, np.ndarray, bool)):
        raise FormulaValidationError(f"Expected scalar number for {arg_name}, got series/array")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise FormulaValidationError(f"Invalid numeric {arg_name}: {val!r}") from exc
    if not np.isfinite(num):
        raise FormulaValidationError(f"Non-finite {arg_name}: {val!r}")
    return num


def _coerce_window(val: Any) -> int:
    w = int(round(_coerce_scalar(val, "window")))
    if w < MIN_WINDOW or w > MAX_WINDOW:
        raise FormulaValidationError(f"Window parameter {w} must be in [{MIN_WINDOW}, {MAX_WINDOW}]")
    return w


def _as_series(val: Any, index: pd.Index) -> pd.Series:
    if isinstance(val, pd.Series):
        return val
    return pd.Series(float(val), index=index, dtype="float64")


def _eval_node(
    node: ast.AST,
    df: pd.DataFrame,
    params: dict[str, float | int],
    deadline: float,
) -> Any:
    """Safely interpret a validated AST node against OHLCV DataFrame."""
    if time.perf_counter() > deadline:
        raise FormulaTimeoutError("Formula evaluation exceeded strict 2.0s execution budget")

    idx = df.index
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, df, params, deadline)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in params:
            return params[node.id]
        if node.id == "vwap":
            tp = (df["high"] + df["low"] + df["close"]) / 3.0
            vol = df["volume"].clip(lower=0.0)
            return safe_div((tp * vol).rolling(20, min_periods=1).sum(), vol.rolling(20, min_periods=1).sum(), fill=float("nan")).fillna(df["close"])
        return df[node.id].astype("float64")
    if isinstance(node, ast.UnaryOp):
        val = _eval_node(node.operand, df, params, deadline)
        if isinstance(node.op, ast.UAdd):
            if isinstance(val, pd.Series) and pd.api.types.is_bool_dtype(val):
                raise FormulaValidationError("Unary '+' cannot be applied to boolean expression")
            return +val
        if isinstance(node.op, ast.USub):
            if isinstance(val, pd.Series) and pd.api.types.is_bool_dtype(val):
                raise FormulaValidationError("Unary '-' cannot be applied to boolean expression")
            return -val
        if isinstance(node.op, ast.Not):
            return ~_as_series(val, idx).astype(bool)
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, df, params, deadline)
        right = _eval_node(node.right, df, params, deadline)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return safe_div(_as_series(left, idx), _as_series(right, idx), fill=0.0)
    if isinstance(node, ast.BoolOp):
        vals = [_as_series(_eval_node(v, df, params, deadline), idx).astype(bool) for v in node.values]
        acc = vals[0]
        for nxt in vals[1:]:
            acc = (acc & nxt) if isinstance(node.op, ast.And) else (acc | nxt)
        return acc
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, df, params, deadline)
        acc = pd.Series(True, index=idx, dtype=bool)
        cur_left = left
        for op, comp in zip(node.ops, node.comparators):
            right = _eval_node(comp, df, params, deadline)
            if isinstance(op, ast.Gt):
                step = cur_left > right
            elif isinstance(op, ast.GtE):
                step = cur_left >= right
            elif isinstance(op, ast.Lt):
                step = cur_left < right
            elif isinstance(op, ast.LtE):
                step = cur_left <= right
            elif isinstance(op, ast.Eq):
                step = cur_left == right
            else:
                step = cur_left != right
            acc = acc & _as_series(step, idx).fillna(False).astype(bool)
            cur_left = right
        return acc
    if isinstance(node, ast.IfExp):
        cond = _as_series(_eval_node(node.test, df, params, deadline), idx).fillna(False).astype(bool)
        t_val = _as_series(_eval_node(node.body, df, params, deadline), idx)
        f_val = _as_series(_eval_node(node.orelse, df, params, deadline), idx)
        return pd.Series(np.where(cond, t_val, f_val), index=idx, dtype="float64")
    if isinstance(node, ast.Call):
        fn_name = node.func.id  # type: ignore[attr-defined]
        args = [_eval_node(a, df, params, deadline) for a in node.args]
        return _dispatch_fn(fn_name, args, df, idx)
    raise FormulaValidationError(f"Unsupported AST construct: {type(node).__name__}")


def _dispatch_fn(fn_name: str, args: list[Any], df: pd.DataFrame, idx: pd.Index) -> pd.Series:
    """Execute one whitelisted causal indicator primitive."""
    if fn_name == "atr":
        if len(args) != 1:
            raise FormulaValidationError("atr(window) expects 1 argument")
        return atr(df, _coerce_window(args[0]))

    if fn_name in {"sma", "ema", "wma", "dema", "tema", "hma", "rsi"}:
        if len(args) != 2:
            raise FormulaValidationError(f"{fn_name}(series, window) expects 2 arguments")
        s = _as_series(args[0], idx)
        w = _coerce_window(args[1])
        fn_map = {"sma": sma, "ema": ema, "wma": wma, "dema": dema, "tema": tema, "hma": hma, "rsi": rsi}
        return fn_map[fn_name](s, w)

    if fn_name == "roc":
        if len(args) != 2:
            raise FormulaValidationError("roc(series, window) expects 2 arguments")
        s = _as_series(args[0], idx).astype("float64")
        w = _coerce_window(args[1])
        return 100.0 * safe_div(s - s.shift(w), s.shift(w), fill=0.0)

    if fn_name == "pct_change":
        if len(args) != 2:
            raise FormulaValidationError("pct_change(series, window) expects 2 arguments")
        s = _as_series(args[0], idx).astype("float64")
        w = _coerce_window(args[1])
        return safe_div(s - s.shift(w), s.shift(w), fill=0.0)

    if fn_name == "shift":
        if len(args) != 2:
            raise FormulaValidationError("shift(series, lag) expects 2 arguments")
        lag = int(round(_coerce_scalar(args[1], "lag")))
        if lag < 0 or lag > MAX_WINDOW:
            raise FormulaValidationError(f"Causal shift lag {lag} must be in [0, {MAX_WINDOW}] (negative lookahead forbidden)")
        return _as_series(args[0], idx).shift(lag)

    if fn_name in {"bb_upper", "bb_lower", "bb_mid"}:
        if len(args) not in (2, 3):
            raise FormulaValidationError(f"{fn_name}(series, window, [num_std]) expects 2 or 3 arguments")
        s = _as_series(args[0], idx).astype("float64")
        w = _coerce_window(args[1])
        std_k = _coerce_scalar(args[2], "num_std") if len(args) == 3 else 2.0
        mid = sma(s, w)
        if fn_name == "bb_mid":
            return mid
        sd = s.rolling(w, min_periods=w).std(ddof=0)
        return mid + std_k * sd if fn_name == "bb_upper" else mid - std_k * sd

    if fn_name in {"rolling_max", "rolling_min", "rolling_std", "zscore"}:
        if len(args) != 2:
            raise FormulaValidationError(f"{fn_name}(series, window) expects 2 arguments")
        s = _as_series(args[0], idx).astype("float64")
        w = _coerce_window(args[1])
        if fn_name == "rolling_max":
            return s.rolling(w, min_periods=w).max()
        if fn_name == "rolling_min":
            return s.rolling(w, min_periods=w).min()
        sd = s.rolling(w, min_periods=w).std(ddof=0)
        if fn_name == "rolling_std":
            return sd
        return safe_div(s - sma(s, w), sd.clip(lower=EPS), fill=0.0)

    if fn_name == "abs":
        if len(args) != 1:
            raise FormulaValidationError("abs(x) expects 1 argument")
        return _as_series(args[0], idx).abs()

    if fn_name in {"min", "max"}:
        if len(args) != 2:
            raise FormulaValidationError(f"{fn_name}(a, b) expects 2 arguments")
        a = _as_series(args[0], idx)
        b = _as_series(args[1], idx)
        return pd.concat([a, b], axis=1).min(axis=1) if fn_name == "min" else pd.concat([a, b], axis=1).max(axis=1)

    if fn_name == "clip":
        if len(args) != 3:
            raise FormulaValidationError("clip(x, lo, hi) expects 3 arguments")
        lo = _coerce_scalar(args[1], "lo")
        hi = _coerce_scalar(args[2], "hi")
        return _as_series(args[0], idx).clip(lower=lo, upper=hi)

    if fn_name in {"cross_above", "cross_below"}:
        if len(args) != 2:
            raise FormulaValidationError(f"{fn_name}(a, b) expects 2 arguments")
        a = _as_series(args[0], idx).astype("float64")
        b = _as_series(args[1], idx).astype("float64")
        c = crossover(a, b)
        return (c == 1) if fn_name == "cross_above" else (c == -1)

    raise FormulaValidationError(f"Unknown DSL function '{fn_name}'")


@dataclass(frozen=True)
class FormulaEvaluationOutput:
    """Result returned by Scenario 3 Formula AST Evaluator."""

    formula_expr: str
    symbol: str
    timeframe: str
    horizon: int
    n_grid_evaluated: int
    best_params: dict[str, float | int]
    n_trades: int
    win_rate: float
    expectancy_bps: float
    sharpe_annualized: float
    max_drawdown: float
    spa_p_value: float
    cscv_pbo: float
    verdict: str
    elapsed_ms: float
    grid_results: list[dict[str, Any]]


def _evaluate_formula_worker(
    df: pd.DataFrame,
    formula_expr: str,
    symbol: str,
    timeframe: str,
    horizon: int,
    cost_bps: float,
    param_grid_spec: dict[str, list[int | float]] | None,
    timeout_sec: float,
) -> FormulaEvaluationOutput:
    t0 = time.perf_counter()
    deadline = t0 + max(0.0, float(timeout_sec))
    tree, grid_combos = validate_formula_and_grid(formula_expr, param_grid_spec)

    dense_cols: list[np.ndarray] = []
    bench_ref: np.ndarray | None = None
    grid_rows: list[dict[str, Any]] = []

    for combo in grid_combos:
        raw_out = _as_series(_eval_node(tree, df, combo, deadline), df.index)
        if raw_out.dtype == bool:
            sig = pd.Series(np.where(raw_out.fillna(False), 1, 0), index=df.index, dtype="int8")
        else:
            num = pd.to_numeric(raw_out, errors="coerce").fillna(0.0).to_numpy(dtype=np.float64)
            arr = np.zeros(len(num), dtype="int8")
            arr[num > 0.0] = 1
            arr[num < 0.0] = -1
            sig = pd.Series(arr, index=df.index, dtype="int8")
        # Suppress first 5 bars safely
        sig.iloc[: min(5, len(sig))] = 0

        res = run_causal_backtest(
            df=df,
            signals=sig,
            model_id="STUDIO_CUSTOM_DSL",
            symbol=symbol,
            timeframe=timeframe,
            horizon=horizon,
            cost_bps=cost_bps,
            include_regime_breakdown=False,
        )
        if time.perf_counter() > deadline:
            raise FormulaTimeoutError(f"Formula evaluation exceeded {timeout_sec:.1f}s budget during backtest")
        summary = res.scorecards[0]
        dense_cols.append(res.dense_net_returns)
        if bench_ref is None:
            bench_ref = res.benchmark_returns
        grid_rows.append(
            {
                "params": dict(combo),
                "n_trades": summary.n_trades,
                "win_rate": round(summary.win_rate, 4),
                "expectancy_bps": round(summary.expectancy_bps, 2),
                "sharpe_annualized": round(summary.sharpe_annualized, 4),
                "max_drawdown": round(summary.max_drawdown, 4),
            }
        )

    if time.perf_counter() > deadline:
        raise FormulaTimeoutError(f"Formula evaluation exceeded {timeout_sec:.1f}s budget before SPA/PBO")
    mat = np.column_stack(dense_cols)
    excess = mat - bench_ref[:, None] if bench_ref is not None else mat
    spa_res = run_hansen_spa_test(excess, n_boot=250, avg_block_len=max(10, horizon), seed=42)
    if mat.shape[1] >= 2 and mat.shape[0] >= 40:
        pbo_res = compute_cscv_pbo(mat, n_blocks=8)
        pbo_val = pbo_res.pbo
    else:
        pbo_val = 0.5

    best_idx = int(np.argmax([r["sharpe_annualized"] for r in grid_rows]))
    best = grid_rows[best_idx]
    _, raw_p = compute_hac_raw_pvalues(excess[:, [best_idx]])
    verdict = (
        "VERIFIED_SURVIVOR"
        if (best["n_trades"] >= 20 and best["expectancy_bps"] > 0 and spa_res.p_value_consistent <= 0.10 and pbo_val <= 0.45 and raw_p[0] <= 0.05)
        else ("MARGINAL_EDGE" if best["n_trades"] >= 15 and best["expectancy_bps"] > 0 and spa_res.p_value_consistent <= 0.25 else "SNOOPING_NOISE")
    )
    if best["n_trades"] < 10:
        verdict = "INSUFFICIENT_DATA"

    return FormulaEvaluationOutput(
        formula_expr=formula_expr,
        symbol=symbol,
        timeframe=timeframe,
        horizon=horizon,
        n_grid_evaluated=len(grid_rows),
        best_params=best["params"],
        n_trades=int(best["n_trades"]),
        win_rate=float(best["win_rate"]),
        expectancy_bps=float(best["expectancy_bps"]),
        sharpe_annualized=float(best["sharpe_annualized"]),
        max_drawdown=float(best["max_drawdown"]),
        spa_p_value=round(float(spa_res.p_value_consistent), 4),
        cscv_pbo=round(float(pbo_val), 4),
        verdict=verdict,
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        grid_results=grid_rows,
    )


def evaluate_formula_sandbox(
    df: pd.DataFrame,
    formula_expr: str,
    symbol: str = "UNKNOWN",
    timeframe: str = "1D",
    horizon: int = 5,
    cost_bps: float = 35.0,
    param_grid_spec: dict[str, list[int | float]] | None = None,
    timeout_sec: float = DEFAULT_TIMEOUT_SECONDS,
    isolate_process: bool = False,
) -> FormulaEvaluationOutput:
    """Validate and run custom TA formula in bounded sandbox with hard timeout guard."""
    # Validate syntax/AST/grid upfront so invalid requests fail immediately in <1ms
    validate_formula_and_grid(formula_expr, param_grid_spec)
    if isolate_process:
        with ProcessPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(
                _evaluate_formula_worker,
                df,
                formula_expr,
                symbol,
                timeframe,
                horizon,
                cost_bps,
                param_grid_spec,
                timeout_sec,
            )
            try:
                return fut.result(timeout=timeout_sec)
            except FutureTimeout as exc:
                raise FormulaTimeoutError(f"Sandbox subprocess exceeded {timeout_sec}s timeout") from exc

    return _evaluate_formula_worker(
        df=df,
        formula_expr=formula_expr,
        symbol=symbol,
        timeframe=timeframe,
        horizon=horizon,
        cost_bps=cost_bps,
        param_grid_spec=param_grid_spec,
        timeout_sec=timeout_sec,
    )
