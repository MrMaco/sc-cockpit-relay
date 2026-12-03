"""Threads of the bridge must not hide threading.Thread's own attributes (Python 3.12 calls self._stop() in join)."""
import ast
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_no_thread_attribute_is_overwritten():
    own = {name for name in dir(threading.Thread) if name.startswith("_") and not name.startswith("__")}
    own |= {"_stop", "_started", "_target", "_args", "_kwargs", "_name", "_daemonic", "_ident", "_tstate_lock",
            "_is_stopped", "_handle", "_stderr", "_invoke_excepthook"}        # differ per Python version
    bad = []
    for path in sorted((ROOT / "bridge").glob("*.py")):
        for cls in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(cls, ast.ClassDef) or not any(ast.unparse(b).endswith("Thread") for b in cls.bases):
                continue
            for node in ast.walk(cls):
                if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store) \
                        and isinstance(node.value, ast.Name) and node.value.id == "self" and node.attr in own:
                    bad.append(f"{path.name}:{node.lineno} {cls.name}: self.{node.attr}")
    assert bad == []
