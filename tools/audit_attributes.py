"""Static audit for widget attributes that are read but never created.

Targets the v1.1.0 startup-crash class: `self.enter_btn` used by a toolbar and
a busy handler but never assigned in `__init__`. Dataclass fields, class
annotations, methods and inherited Qt members are ignored.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

QT_MEMBERS = {
    "setWindowTitle", "setWindowIcon", "resize", "setMinimumSize", "setCentralWidget",
    "setStatusBar", "statusBar", "restoreGeometry", "saveGeometry", "setWidget",
    "setWidgetResizable", "setFrameShape", "viewport", "window", "rect", "close",
    "setStyleSheet", "setObjectName", "setCheckable", "setCursor", "setMinimumHeight",
    "setSizePolicy", "setAlignment", "setFixedSize", "setWindowFlags", "setLayout",
    "setContentsMargins", "setSpacing", "setVisible", "setEnabled", "update", "show",
    "hide", "deleteLater", "setParent",
}

WIDGET_SUFFIXES = (
    "_btn", "_button", "_label", "_bar", "_table", "_list", "_input", "_view",
    "_combo", "_edit", "_spin", "_check", "_panel", "_card", "_box", "_area",
    "_preview", "_sessions", "_notes", "_status",
)


def class_scope(node: ast.ClassDef) -> tuple[set[str], set[str]]:
    assigned: set[str] = set()
    methods: set[str] = set()
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            methods.add(child.name)
        if isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
            assigned.add(child.target.id)
    for child in ast.walk(node):
        if isinstance(child, ast.Attribute) and isinstance(child.ctx, ast.Store):
            if isinstance(child.value, ast.Name) and child.value.id == "self":
                assigned.add(child.attr)
    return assigned, methods


def audit_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    problems: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        assigned, methods = class_scope(node)
        known = assigned | methods | QT_MEMBERS
        for child in ast.walk(node):
            if not isinstance(child, ast.Attribute) or not isinstance(child.ctx, ast.Load):
                continue
            if not (isinstance(child.value, ast.Name) and child.value.id == "self"):
                continue
            attr = child.attr
            if attr.startswith("__") or attr in known:
                continue
            direct_chain = isinstance(getattr(child, "parent", None), ast.Attribute)
            looks_like_widget = attr.endswith(WIDGET_SUFFIXES)
            if direct_chain or looks_like_widget:
                problems.append(
                    f"{path.relative_to(ROOT)}:{child.lineno}: "
                    f"{node.name} reads self.{attr} but never assigns it")
    return sorted(set(problems))


def main() -> int:
    problems: list[str] = []
    for path in sorted(ROOT.glob("nexora/*.py")):
        problems.extend(audit_file(path))
    if problems:
        print("\n".join(problems))
        print(f"\n{len(problems)} problem(s) found", file=sys.stderr)
        return 1
    print("attribute audit: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
