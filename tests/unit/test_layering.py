"""检查 plan.md“分层依赖规则”：每层只能导入允许的层。"""

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"

# 层 -> 允许导入的 backend 模块前缀（本层自身总是允许）
ALLOWED: dict[str, tuple[str, ...]] = {
    "data": ("backend.config",),
    "market": ("backend.config",),
    "engine": ("backend.config", "backend.market"),
    "strategies": (
        "backend.config",
        "backend.engine.objects",
        "backend.engine.constants",
        "backend.engine.interfaces",
        "backend.data.repository",
    ),
    "analysis": ("backend.config", "backend.engine.objects", "backend.engine.constants"),
    "storage": (
        "backend.config",
        "backend.engine.objects",
        "backend.engine.constants",
        "backend.analysis",
    ),
    "api": ("backend",),
}


def _backend_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return [n for n in names if n == "backend" or n.startswith("backend.")]


def test_layers_only_import_allowed_layers():
    violations = []
    for layer, allowed in ALLOWED.items():
        own = f"backend.{layer}"
        for py in (BACKEND / layer).rglob("*.py"):
            for name in _backend_imports(py):
                if name == own or name.startswith(own + "."):
                    continue
                if any(name == a or name.startswith(a + ".") for a in allowed):
                    continue
                violations.append(f"{py.relative_to(BACKEND.parent)} 导入了 {name}")
    assert not violations, "\n".join(violations)
