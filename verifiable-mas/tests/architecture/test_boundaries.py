import ast
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SDK = ROOT / "src/verifiable_mas"
NETWORK = {"socket", "httpx", "urllib", "requests", "http", "aiohttp", "websocket", "websockets"}
FRAMEWORKS = NETWORK | {
    "fastapi",
    "starlette",
    "uvicorn",
    "opentelemetry",
    "eth_hash",
    "eth_account",
    "eth_abi",
    "web3",
    "langgraph",
}
DOMAIN = {"examples", "bs4", "firecrawl", "search_firecrawl"}
LAYER_IMPORTS = {
    "core": {"core"},
    "anchor": {"core", "anchor"},
    "observe": {"observe", "core", "anchor.protocol"},
    "verify": {"verify", "core", "anchor.protocol", "anchor.snapshot"},
}


def imported_modules(path: Path) -> set[str]:
    package = ".".join(path.parent.relative_to(SDK.parent).parts)
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            modules.add(base)
            modules.update(base + "." + alias.name for alias in node.names)
    return modules


def test_import_boundaries() -> None:
    violations: list[str] = []
    for path in sorted(SDK.rglob("*.py")):
        relative = path.relative_to(SDK)
        layer = relative.parts[0]
        forbidden = DOMAIN | (
            FRAMEWORKS if layer == "core" else NETWORK if layer == "verify" else set[str]()
        )
        for module in sorted(imported_modules(path)):
            root = module.partition(".")[0]
            internal = module.removeprefix("verifiable_mas.")
            if (
                root in forbidden
                or (layer == "core" and root.startswith("eth_"))
                or (
                    root == "verifiable_mas"
                    and internal != "verifiable_mas"
                    and layer in LAYER_IMPORTS
                    and not any(
                        internal == allowed
                        or internal.startswith(allowed + ".")
                        or allowed.startswith(internal + ".")
                        for allowed in LAYER_IMPORTS[layer]
                    )
                )
            ):
                violations.append(f"{relative} imports {module}")
    assert not violations, "\n".join(violations)


def test_agents_md_stays_lean() -> None:
    assert len((ROOT / "AGENTS.md").read_text().splitlines()) < 40
