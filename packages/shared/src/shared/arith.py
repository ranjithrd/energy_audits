"""Evaluates plain arithmetic over named values, rejecting anything else. Used where a formula comes
from a model (DPR working, an agent's derived input) and must never be executed as code."""

import ast
import operator

_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}


# The only bare numbers a model-written formula may contain: unit conversions and calendar factors.
# Any other figure must come in through a named, checked source, or the formula could smuggle in a
# number the model made up.
CONVERSION_FACTORS = frozenset(
    {
        0,  # a fuel or load fully displaced (a gasifier's coal after, solar's kerosene after) is a real zero
        1,
        2,
        10,
        12,
        24,
        60,
        100,
        365,
        1000,
        3600,
        100000,  # lakh
        1000000,
        10000000,  # crore
        0.746,  # kW per hp
        860,  # kcal per kWh
        4.1868,  # kJ per kcal
        4.186,
        4.18,
    }
)


def unknown_literals(expression: str) -> list[float]:
    """Bare numbers in the expression that are not conversion factors."""
    return [
        float(node.value)
        for node in ast.walk(ast.parse(expression, mode="eval"))
        if isinstance(node, ast.Constant)
        and isinstance(node.value, int | float)
        and not any(abs(node.value - f) <= 1e-9 * max(f, 1) for f in CONVERSION_FACTORS)
    ]


def safe_eval(expression: str, names: dict[str, float]) -> float:
    def visit(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
            return float(node.value)
        if isinstance(node, ast.Name):
            return names[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -visit(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            return _OPERATORS[type(node.op)](visit(node.left), visit(node.right))
        raise ValueError(f"disallowed expression: {type(node).__name__}")

    return visit(ast.parse(expression, mode="eval"))
