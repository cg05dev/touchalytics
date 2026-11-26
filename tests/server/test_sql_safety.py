"""Static checks that no request value can become SQL text (Req 6.4.3, 9.3.3, TC-API-09).

All SQL lives in repository.py as module-level `text(...)` constants. The only interpolation
allowed is the three column lists built from features.FEATURE_COLUMNS (constants). Nothing else
in the package may build SQL or touch the database driver directly.
"""
import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "server" / "touchalytics_server"
ALLOWED_INTERPOLATIONS = {"_COLS", "_PARAMS", "_SET"}


def _tree(name: str) -> ast.Module:
    return ast.parse((PACKAGE / name).read_text(encoding="utf-8"))


def _calls(tree, func_name):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Name) and f.id == func_name) or (isinstance(f, ast.Attribute) and f.attr == func_name):
                yield node


def _constant_sql(node: ast.expr) -> bool:
    """A string literal, an f-string over the allowed column lists, or literals joined by +."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, ast.JoinedStr):
        return all(isinstance(v, ast.Constant) or (
            isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Name)
            and v.value.id in ALLOWED_INTERPOLATIONS and v.format_spec is None) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _constant_sql(node.left) and _constant_sql(node.right)
    return False


def test_every_statement_is_a_module_level_constant():
    tree = _tree("repository.py")
    module_level = {id(stmt.value) for stmt in tree.body if isinstance(stmt, ast.Assign)}
    calls = list(_calls(tree, "text"))
    assert len(calls) >= 10
    for call in calls:
        assert id(call) in module_level, f"text() call inside a function at line {call.lineno}"
        assert len(call.args) == 1 and _constant_sql(call.args[0]), f"non-constant SQL at line {call.lineno}"


def test_column_lists_come_from_the_feature_constants():
    tree = _tree("repository.py")
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and stmt.targets[0].id in ALLOWED_INTERPOLATIONS:
            names = {n.id for n in ast.walk(stmt.value) if isinstance(n, ast.Name)}
            assert names <= {"FEATURE_COLUMNS", "c"}, ast.unparse(stmt)


def test_execute_only_receives_named_statements():
    tree = _tree("repository.py")
    constants = {stmt.targets[0].id for stmt in tree.body if isinstance(stmt, ast.Assign)}
    for call in _calls(tree, "execute"):
        first = call.args[0]
        assert isinstance(first, ast.Name) and first.id in constants, \
            f"execute() with something other than a statement constant at line {call.lineno}"


def _imports(tree) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_no_other_module_builds_sql_or_uses_the_driver():
    for path in PACKAGE.glob("*.py"):
        if path.name in ("repository.py", "db.py"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not list(_calls(tree, "text")), f"{path.name} builds SQL"
        assert not list(_calls(tree, "execute")), f"{path.name} executes SQL"
        assert "pymysql" not in _imports(tree), f"{path.name} uses the driver directly"


def test_service_does_not_use_firebase():
    """Req 7.4.1: Phase 2 storage is MySQL only; Phase 1 data arrives through the migration."""
    for path in PACKAGE.glob("*.py"):
        imports = _imports(ast.parse(path.read_text(encoding="utf-8")))
        assert not {i for i in imports if "firebase" in i}, path.name
