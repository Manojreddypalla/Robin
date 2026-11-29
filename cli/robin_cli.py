"""Native Robin 3.0 CLI sharing the backend service layer."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import typer
from rich.console import Console
from rich.markdown import Markdown

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core.config import get_settings
from backend.app.core.db import create_thread, init_db
from backend.app.routers.health import health_check
from backend.app.services.external_agents_service import (
    detect_external_agents,
    run_external_agent,
)
from backend.app.services.literature_engine import (
    find_page_highlight_boxes,
    query_literature_hybrid,
    read_book_pages,
    sync_books_catalog,
)
from backend.app.services.mcp_client_service import (
    ensure_default_reference_server,
    list_mcp_servers,
    probe_mcp_server,
)
from backend.app.services.memory_service import (
    add_memory_entry,
    list_all_memories,
    search_memories,
)
from backend.app.services.model_gateway import get_model_inventory, list_ollama_models
from backend.app.services.orchestrator import stream_chat_turn
from backend.app.services.provider_service import (
    create_provider,
    discover_provider_models,
    get_unified_model_catalog,
    list_providers,
    update_provider,
)
from backend.app.services.repo_engine import (
    get_repo_git_log,
    list_repo_tree_children,
    search_repo_identifiers,
    sync_repos_catalog,
)
from backend.app.services.research_service import run_deep_research

app = typer.Typer(help="Robin 3.0 — Local-First Agentic Intelligence CLI")
books_app = typer.Typer(help="Literature Intelligence Engine commands")
repos_app = typer.Typer(help="Code Archaeologist repository commands")
memory_app = typer.Typer(help="Personal Memory commands")
mcp_app = typer.Typer(help="MCP Host/Client commands")
providers_app = typer.Typer(help="Universal Model Provider commands")
models_app = typer.Typer(help="Local & Cloud Model commands")
agents_app = typer.Typer(help="External CLI Agent commands (Codex, Gemini, Claude)")

app.add_typer(books_app, name="books")
app.add_typer(repos_app, name="repos")
app.add_typer(memory_app, name="memory")
app.add_typer(mcp_app, name="mcp")
app.add_typer(providers_app, name="providers")
app.add_typer(models_app, name="models")
app.add_typer(agents_app, name="agents")

console = Console()


@app.command()
def status(
    json_output: bool = typer.Option(
        False, "--json", help="Machine-readable JSON output"
    ),
):
    """Show Robin 3.0 system and service health."""
    init_db()
    h = health_check()
    if json_output:
        typer.echo(json.dumps(h, indent=2))
    else:
        console.print(f"[bold cyan]{h['app_name']} v{h['version']}[/bold cyan]")
        for name, info in h["services"].items():
            console.print(f"  • [bold]{name}[/bold]: {info}")


@app.command()
def doctor():
    """Diagnose hardware, local models, Qdrant, and external CLI readiness."""
    init_db()
    inv = get_model_inventory()
    hw = inv["hardware"]
    console.print(
        f"[bold]Hardware:[/bold] {hw['cpu_count']} CPUs | "
        f"RAM {hw['ram_available_gb']}/{hw['ram_total_gb']} GB | "
        f"GPU: {hw['gpu_name']} ({hw['vram_free_mb']}/{hw['vram_total_mb']} MB free)"
    )
    console.print(
        f"[bold]Ollama:[/bold] reachable={inv['providers']['ollama']['reachable']} "
        f"models={[m['model'] for m in inv['providers']['ollama']['models']]}"
    )
    console.print(
        f"[bold]Local generation ready:[/bold] {inv['local_generation_ready']}"
    )
    console.print(
        f"[bold]External CLIs:[/bold] {[(a['id'], a['installed']) for a in detect_external_agents()]}"
    )


@app.command()
def ask(
    prompt: str = typer.Argument(..., help="Question for Robin"),
    agent: str = typer.Option(
        "auto",
        "--agent",
        help="auto | repo_search | book_search | personal_search | specialist | oracle",
    ),
    engine: str = typer.Option("1", "--engine", help="1=Local Ollama, 2=Gemini Cloud"),
    provider_id: str = typer.Option(
        None, "--provider", help="Optional provider ID from `providers list`"
    ),
    model_id: str = typer.Option(None, "--model", help="Optional model ID override"),
    book: str = typer.Option(
        None, "--book", help="Scope book_search to a specific book"
    ),
    repo: str = typer.Option(
        None, "--repo", help="Scope repo_search to a specific repository"
    ),
    source_only: bool = typer.Option(
        False, "--source-only", help="Restrict answer strictly to retrieved evidence"
    ),
    temporary: bool = typer.Option(
        False, "--temp", help="Do not save this turn to personal memory"
    ),
):
    """Ask Robin a single question with streamed Markdown output."""
    init_db()
    t = create_thread(title=prompt[:50], model_choice=engine)

    async def _run():
        async for ev in stream_chat_turn(
            thread_id=t["id"],
            user_message=prompt,
            model_choice=engine,
            provider_id=provider_id,
            model_id=model_id,
            agent_mode=agent,
            source_only=source_only,
            temporary=temporary,
            book_id=book,
            repo_id=repo,
        ):
            if ev["type"] == "token":
                console.print(ev["content"], end="")
            elif ev["type"] == "citations":
                console.print("\n\n[bold yellow]Citations:[/bold yellow]")
                for c in ev["citations"]:
                    console.print(
                        f"  - {c['title']} ({c['source']}) pages={c.get('pages', [])}"
                    )
            elif ev["type"] == "error":
                console.print(f"\n[red]Error: {ev['message']}[/red]")
        console.print()

    asyncio.run(_run())


@app.command()
def chat(
    engine: str = typer.Option("1", "--engine", help="1=Local Ollama, 2=Gemini Cloud"),
    agent: str = typer.Option("auto", "--agent", help="Initial agent mode"),
    source_only: bool = typer.Option(
        False, "--source-only", help="Strict source-only mode"
    ),
):
    """Start an interactive multi-turn terminal chat session."""
    init_db()
    thread = create_thread(title="CLI Session", model_choice=engine)
    tid = thread["id"]
    cur_agent = agent
    cur_engine = engine
    cur_source_only = source_only
    cur_provider = None
    cur_model = None

    console.print(
        f"[bold cyan]Robin 3.0 Interactive CLI[/bold cyan] (thread={tid[:8]})"
    )
    console.print(
        "Commands: /agent <mode>, /engine <1|2>, /model <id>, /source-only, /exit"
    )

    async def _turn(msg: str):
        async for ev in stream_chat_turn(
            thread_id=tid,
            user_message=msg,
            model_choice=cur_engine,
            provider_id=cur_provider,
            model_id=cur_model,
            agent_mode=cur_agent,
            source_only=cur_source_only,
        ):
            if ev["type"] == "token":
                console.print(ev["content"], end="")
            elif ev["type"] == "citations":
                console.print("\n[yellow]Sources:[/yellow]")
                for c in ev["citations"]:
                    console.print(
                        f"  • {c['title']} ({c['source']}) pages={c.get('pages', [])}"
                    )
            elif ev["type"] == "error":
                console.print(f"\n[red]Error: {ev['message']}[/red]")
        console.print()

    while True:
        try:
            user_in = input("\nYou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user_in:
            continue
        if user_in in ("/exit", "/quit", "exit", "quit"):
            break
        if user_in.startswith("/agent "):
            cur_agent = user_in.split(" ", 1)[1].strip()
            console.print(f"[green]Agent set to: {cur_agent}[/green]")
            continue
        if user_in.startswith("/engine "):
            cur_engine = user_in.split(" ", 1)[1].strip()
            console.print(f"[green]Engine set to: {cur_engine}[/green]")
            continue
        if user_in.startswith("/model "):
            cur_model = user_in.split(" ", 1)[1].strip()
            console.print(f"[green]Model override set to: {cur_model}[/green]")
            continue
        if user_in == "/source-only":
            cur_source_only = not cur_source_only
            console.print(f"[green]Source-only: {cur_source_only}[/green]")
            continue

        console.print("[bold cyan]Robin>[/bold cyan] ", end="")
        asyncio.run(_turn(user_in))


@app.command()
def research(
    query: str = typer.Argument(..., help="Research topic"),
    mode: str = typer.Option(
        "standard", "--mode", help="standard | deep | academic | local | combined"
    ),
    engine: str = typer.Option("1", "--engine", help="1=Local Ollama, 2=Gemini Cloud"),
):
    """Run stateful iterative deep research and print the Markdown report."""
    init_db()
    res = asyncio.run(run_deep_research(query=query, mode=mode, model_choice=engine))
    console.print(Markdown(res.get("report_md", "")))


# ---------------- MODELS ----------------
@models_app.command("list")
def models_list():
    """List hardware, installed Ollama models, and capability registry."""
    typer.echo(json.dumps(get_model_inventory(), indent=2))


@models_app.command("pull")
def models_pull(
    model: str = typer.Argument(..., help="Ollama model tag, e.g. qwen3:4b"),
):
    """Pull a local model into Ollama."""
    init_db()
    s = get_settings()
    url = f"{s.ollama_base_url.rstrip('/')}/api/pull"
    console.print(f"Pulling [bold]{model}[/bold] from {url}…")
    with httpx.stream(
        "POST", url, json={"name": model, "stream": True}, timeout=None
    ) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line:
                data = json.loads(line)
                if data.get("total") and data.get("completed"):
                    pct = round((data["completed"] / data["total"]) * 100)
                    console.print(f"  {data.get('status')}: {pct}%", end="\r")
                elif data.get("status"):
                    console.print(f"  {data['status']}")
    oll = list_ollama_models()
    names = [m["model"] for m in oll.get("models", [])]
    if names:
        update_provider("ollama-local", {"models": names, "enabled": True})
    console.print(f"[green]Done! Installed Ollama models: {names}[/green]")


# ---------------- PROVIDERS ----------------
@providers_app.command("list")
def providers_list():
    """List configured providers (secrets masked)."""
    init_db()
    for p in list_providers():
        console.print(
            f"• [bold]{p['id']}[/bold] ({p['provider_type']}) enabled={p['enabled']} models={p['models']} key={p['api_key_masked'] or 'none'}"
        )


@providers_app.command("catalog")
def providers_catalog():
    """List unified model catalog across all enabled providers."""
    init_db()
    for m in get_unified_model_catalog():
        console.print(
            f"• {m['provider_name']} :: [bold]{m['model']}[/bold] (local={m['is_local']})"
        )


@providers_app.command("add")
def providers_add(
    name: str,
    provider_type: str = typer.Option(
        ...,
        "--type",
        help="ollama | gemini | openai | nvidia_nim | anthropic | openrouter | deepseek | groq | custom_openai",
    ),
    base_url: str = typer.Option("", "--url"),
    api_key: str = typer.Option("", "--key"),
    default_model: str = typer.Option("", "--model"),
):
    """Add a new model provider (API key protected with Windows DPAPI)."""
    init_db()
    p = create_provider(
        {
            "name": name,
            "provider_type": provider_type,
            "base_url": base_url,
            "api_key": api_key,
            "default_model": default_model,
            "enabled": True,
        }
    )
    console.print(f"[green]Added provider {p['id']} ({p['name']})[/green]")


@providers_app.command("test")
def providers_test(provider_id: str):
    """Test connection and discover models for a provider."""
    init_db()
    res = discover_provider_models(provider_id)
    typer.echo(json.dumps(res, indent=2))


# ---------------- BOOKS ----------------
@books_app.command("list")
def books_list():
    """List cataloged books in books/."""
    init_db()
    for b in sync_books_catalog():
        console.print(
            f"• [bold]{b['filename']}[/bold] ({b['page_count']} pages) — {b['title']}"
        )


@books_app.command("pages")
def books_pages(book: str, start: int = 1, end: int = 1):
    """Read direct pages from an original PDF."""
    init_db()
    res = read_book_pages(book, start, end)
    for p in res["pages"]:
        console.print(f"\n[bold cyan]--- Page {p['page']} ---[/bold cyan]\n{p['text']}")


@books_app.command("search")
def books_search(query: str, book: str = typer.Option(None, "--book")):
    """Search literature using hybrid Qdrant + lexical fallback."""
    init_db()
    ctx, cites = query_literature_hybrid(query, book_name=book)
    console.print(ctx[:2000])
    console.print(f"\n[bold]Citations:[/bold] {cites}")


@books_app.command("highlights")
def books_highlights(book: str, page: int, query: str):
    """Compute normalized PDF bounding boxes for a passage on a page."""
    init_db()
    boxes = find_page_highlight_boxes(book, page, query)
    typer.echo(json.dumps(boxes, indent=2))


# ---------------- REPOS ----------------
@repos_app.command("list")
def repos_list():
    """List registered repositories in repos/."""
    init_db()
    for r in sync_repos_catalog():
        console.print(
            f"• [bold]{r['name']}[/bold] branch={r['branch']} commit={r['commit_sha']} dirty={r['is_dirty']}"
        )


@repos_app.command("tree")
def repos_tree(repo: str, dir_path: str = typer.Argument("", help="Subdirectory path")):
    """List directory entries lazily in a repository."""
    init_db()
    for item in list_repo_tree_children(repo, dir_path):
        tag = "📁" if item["kind"] == "dir" else "📄"
        console.print(f"{tag} {item['path']}")


@repos_app.command("search")
def repos_search(repo: str, pattern: str):
    """Deterministic identifier search with exact line numbers."""
    init_db()
    for h in search_repo_identifiers(repo, pattern):
        console.print(f"{h['path']}:{h['line']}: {h['text']}")


@repos_app.command("history")
def repos_history(repo: str, limit: int = 10):
    """Show recent git commits for a repository."""
    init_db()
    for line in get_repo_git_log(repo, limit):
        console.print(line)


# ---------------- MEMORY ----------------
@memory_app.command("search")
def memory_search(query: str = typer.Argument("")):
    """Search personal memories."""
    init_db()
    items = search_memories(query) if query else list_all_memories()
    for m in items:
        console.print(f"• [{m.get('source', '')}] {m['content']}")


@memory_app.command("add")
def memory_add(content: str):
    """Save a personal memory entry."""
    init_db()
    m = add_memory_entry(content, source="cli")
    console.print(f"[green]Saved memory {m['id']}[/green]")


# ---------------- MCP ----------------
@mcp_app.command("list")
def mcp_list():
    """List registered MCP servers."""
    init_db()
    ensure_default_reference_server()
    for s in list_mcp_servers():
        console.print(
            f"• {s['id']} :: [bold]{s['name']}[/bold] ({s['transport']}) approved={s['approved']} enabled={s['enabled']}"
        )


@mcp_app.command("test")
def mcp_test(server_id: str):
    """Probe an approved MCP server and list its tools."""
    init_db()
    res = asyncio.run(probe_mcp_server(server_id))
    typer.echo(json.dumps(res, indent=2))


# ---------------- EXTERNAL AGENTS ----------------
@agents_app.command("list")
def agents_list():
    """Detect installed external CLI agents (Codex, Gemini, Claude)."""
    for a in detect_external_agents():
        console.print(
            f"• {a['id']} ({a['label']}) installed={a['installed']} path={a['executable']}"
        )


@agents_app.command("run")
def agents_run(
    agent_id: str,
    prompt: str,
    workdir: str = typer.Option(".", "--workdir"),
    yes: bool = typer.Option(False, "--yes", help="Confirm execution"),
):
    """Run an external CLI agent inside workspace/ or repos/."""
    res = run_external_agent(agent_id, prompt, workdir=workdir, confirmed=yes)
    typer.echo(json.dumps(res, indent=2))


if __name__ == "__main__":
    app()
