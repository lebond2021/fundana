"""作用域感知的未定义名扫描（粗但比没有强）。

对每个 Name(Load)，沿"当前函数 -> 外层函数 -> 模块"作用域链找定义；
找不到且不是内建，就报。闭包、嵌套函数、global 都按链处理。
"""
import ast, builtins, pathlib, sys

BUILTINS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__"}

def bindings(nodes):
    """收集一段作用域内的所有绑定名（赋值/参数/import/def/except/walrus/for）。"""
    names = set()
    for node in nodes:
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                names.add(n.id)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(n.name)
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    names.add((a.asname or a.name).split(".")[0])
            elif isinstance(n, ast.ExceptHandler) and n.name:
                names.add(n.name)
            elif isinstance(n, (ast.Global, ast.Nonlocal)):
                names.update(n.names)
    return names

def params(fn):
    out = {a.arg for a in list(fn.args.posonlyargs) + list(fn.args.args) + list(fn.args.kwonlyargs)}
    if fn.args.vararg: out.add(fn.args.vararg.arg)
    if fn.args.kwarg: out.add(fn.args.kwarg.arg)
    return out

def scan_module(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module_names = bindings(tree.body) | BUILTINS
    problems = []

    def visit(node, scopes):
        """scopes: list[set]，由内到外。"""
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, [params(child) | bindings(child.body)] + scopes)
            elif isinstance(child, ast.Lambda):
                visit(child, [params(child)] + scopes)
            elif isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
                if child.id not in module_names and not any(child.id in s for s in scopes):
                    problems.append((path, child.lineno, child.id))
                visit(child, scopes)
            else:
                visit(child, scopes)

    visit(tree, [])
    return problems

files = []
for r in [pathlib.Path(p) for p in sys.argv[1:]] or [pathlib.Path("fundana")]:
    files += sorted(r.rglob("*.py")) if r.is_dir() else [r]
bad = []
for f in files:
    try:
        bad += scan_module(f)
    except SyntaxError as exc:
        print("SYNTAX", f, exc)
seen = set()
for f, ln, name in bad:
    key = (str(f), ln, name)
    if key in seen:
        continue
    seen.add(key)
    print("%s:%d undefined %s" % (f, ln, name))
print("scanned", len(files), "files,", len(seen), "suspects")