"""Minimal statik tekshiruv: har bir fayldagi aniqlanmagan nomlar va ishlatilmagan importlar (pyflakes o'rnatilmagan muhit uchun).
Ishga tushirish: python scripts/check_names.py"""
import ast, builtins, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILTINS = set(dir(builtins)) | {"__file__", "__name__"}


class Scope(ast.NodeVisitor):
    def __init__(self, tree):
        self.defined = set(BUILTINS)
        self.problems = []
        self.imported = {}
        self.used = set()
        self.tree = tree

    def collect_defs(self, node):
        for n in ast.walk(node):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.defined.add(n.name)
                if not isinstance(n, ast.ClassDef):
                    a = n.args
                    for arg in a.args + a.kwonlyargs + a.posonlyargs + ([a.vararg] if a.vararg else []) + ([a.kwarg] if a.kwarg else []):
                        self.defined.add(arg.arg)
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for al in n.names:
                    nm = (al.asname or al.name).split(".")[0]
                    self.defined.add(nm); self.imported[nm] = n.lineno
            elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                self.defined.add(n.id)
            elif isinstance(n, ast.ExceptHandler) and n.name:
                self.defined.add(n.name)
            elif isinstance(n, ast.Lambda):
                for arg in n.args.args: self.defined.add(arg.arg)
            elif isinstance(n, ast.comprehension):
                for t in ast.walk(n.target):
                    if isinstance(t, ast.Name): self.defined.add(t.id)

    def run(self):
        self.collect_defs(self.tree)
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                self.used.add(n.id)
                if n.id not in self.defined:
                    self.problems.append((n.lineno, f"undefined name '{n.id}'"))
            elif isinstance(n, ast.Attribute):
                pass
        # string annotations / __all__ hisobga olinadi
        src_names = {n.value for n in ast.walk(self.tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        for nm, ln in self.imported.items():
            if nm not in self.used and nm not in src_names and nm != "annotations":
                self.problems.append((ln, f"unused import '{nm}'"))
        return self.problems


bad = 0
for path in sorted(ROOT.rglob("*.py")):
    if any(p in path.parts for p in ("migrations", ".venv", "__pycache__")):
        continue
    tree = ast.parse(path.read_text(), filename=str(path))
    for ln, msg in Scope(tree).run():
        if path.name == "__init__.py" and "unused import" in msg:
            continue
        print(f"{path.relative_to(ROOT)}:{ln}: {msg}"); bad += 1
print("OK" if not bad else f"{bad} muammo")
sys.exit(1 if bad else 0)
