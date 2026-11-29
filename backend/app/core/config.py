"""Runtime configuration, masked credential handling, and .env persistence."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from dotenv import dotenv_values, set_key

ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_PATH = ROOT_DIR / ".env"
DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "robin.db"
BOOKS_DIR = Path(os.getenv("BOOKS_COPY_DIR", str(ROOT_DIR / "books")))
if not BOOKS_DIR.is_absolute():
    BOOKS_DIR = ROOT_DIR / BOOKS_DIR
LITERATURE_DIR = DATA_DIR / "literature"
PERSONAL_DATA_DIR = ROOT_DIR / "personal_data"
REPOS_DIR = ROOT_DIR / "repos"
WORKSPACE_DIR = ROOT_DIR / "workspace"


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 6:
        return "••••"
    return f"••••{value[-4:]}"


@dataclass
class RobinSettings:
    # Identity & Persona
    user_id: str = "user"
    user_name: str = "User"
    user_college: str = ""
    user_grad_year: str = ""
    user_interests: str = ""
    user_vision: str = ""
    user_stack: str = ""

    robin_name: str = "Robin 3.0"
    robin_role: str = "personal AI agent"
    robin_personality: str = "Direct. Warm but focused."
    robin_mentor_areas: str = "AI/ML, engineering"
    app_version: str = "3.0"
    gpu_name: str = "Local GPU"

    # API Keys (backend-only)
    gemini_keys: list[str] = field(default_factory=list)
    news_api_key: str = ""

    # Infrastructure
    qdrant_url: str = "http://127.0.0.1:6333"
    ollama_base_url: str = "http://127.0.0.1:11434"
    mongo_uri: str = "mongodb://localhost:27017"

    # Collections
    repo_collection: str = "robin_knowledge"
    book_collection: str = "robin_literature"
    mem_collection: str = "robin_memories"

    # Models
    router_model: str = "qwen2.5:7b"
    rewrite_model: str = "qwen2.5:7b"
    local_oracle_model: str = "llama3.1:8b"
    gemini_model: str = "gemini-2.5-flash"
    embed_model: str = "nomic-embed-text"
    memory_llm_model: str = "qwen2.5:7b"

    # Neo4j
    neo4j_url: str = "bolt://localhost:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: str = ""
    neo4j_database: str = "neo4j"

    # Runtime flags
    disable_memory_saves: bool = False

    @classmethod
    def load(cls) -> "RobinSettings":
        env = {}
        if ENV_PATH.exists():
            env = {k: (v or "") for k, v in dotenv_values(ENV_PATH).items()}

        def get(key: str, default: str = "") -> str:
            return os.environ.get(key, env.get(key, default))

        raw_keys = get("GEMINI_KEYS", "")
        gemini_keys = [k.strip() for k in raw_keys.split(",") if k.strip()]

        return cls(
            user_id=get("USER_ID", "user"),
            user_name=get("USER_NAME", "User"),
            user_college=get("USER_COLLEGE", ""),
            user_grad_year=get("USER_GRAD_YEAR", ""),
            user_interests=get("USER_INTERESTS", ""),
            user_vision=get("USER_VISION", ""),
            user_stack=get("USER_STACK", ""),
            robin_name=get("ROBIN_NAME", "Robin 3.0"),
            robin_role=get("ROBIN_ROLE", "personal AI agent"),
            robin_personality=get("ROBIN_PERSONALITY", "Direct. Warm but focused."),
            robin_mentor_areas=get("ROBIN_MENTOR_AREAS", "AI/ML, engineering"),
            app_version=get("APP_VERSION", "3.0"),
            gpu_name=get("GPU_NAME", "Local GPU"),
            gemini_keys=gemini_keys,
            news_api_key=get("NEWS_API_KEY", ""),
            qdrant_url=get("QDRANT_URL", "http://127.0.0.1:6333"),
            ollama_base_url=get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            mongo_uri=get("MONGO_URI", "mongodb://localhost:27017"),
            repo_collection=get("REPO_COLLECTION", "robin_knowledge"),
            book_collection=get("BOOK_COLLECTION", "robin_literature"),
            mem_collection=get("MEM_COLLECTION", "robin_memories"),
            router_model=get("ROUTER_MODEL", "qwen2.5:7b"),
            rewrite_model=get("REWRITE_MODEL", "qwen2.5:7b"),
            local_oracle_model=get("LOCAL_ORACLE_MODEL", "llama3.1:8b"),
            gemini_model=get("GEMINI_MODEL", "gemini-2.5-flash"),
            embed_model=get("EMBED_MODEL", "nomic-embed-text"),
            memory_llm_model=get("MEMORY_LLM_MODEL", "qwen2.5:7b"),
            neo4j_url=get("NEO4J_URL", "bolt://localhost:7687"),
            neo4j_username=get("NEO4J_USERNAME", "neo4j"),
            neo4j_password=get("NEO4J_PASSWORD", ""),
            neo4j_database=get("NEO4J_DATABASE", "neo4j"),
            disable_memory_saves=get("DISABLE_MEMORY_SAVES", "false").lower() == "true",
        )

    def to_masked_dict(self, active_key_index: int = 0) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "user_name": self.user_name,
            "user_college": self.user_college,
            "user_grad_year": self.user_grad_year,
            "user_interests": self.user_interests,
            "user_vision": self.user_vision,
            "user_stack": self.user_stack,
            "robin_name": self.robin_name,
            "robin_role": self.robin_role,
            "robin_personality": self.robin_personality,
            "robin_mentor_areas": self.robin_mentor_areas,
            "app_version": self.app_version,
            "gpu_name": self.gpu_name,
            "qdrant_url": self.qdrant_url,
            "ollama_base_url": self.ollama_base_url,
            "repo_collection": self.repo_collection,
            "book_collection": self.book_collection,
            "mem_collection": self.mem_collection,
            "router_model": self.router_model,
            "rewrite_model": self.rewrite_model,
            "local_oracle_model": self.local_oracle_model,
            "gemini_model": self.gemini_model,
            "embed_model": self.embed_model,
            "memory_llm_model": self.memory_llm_model,
            "disable_memory_saves": self.disable_memory_saves,
            "credentials": {
                "gemini_key_count": len(self.gemini_keys),
                "gemini_keys_masked": [_mask_secret(k) for k in self.gemini_keys],
                "active_gemini_key_index": active_key_index
                % max(len(self.gemini_keys), 1),
                "news_api_key_set": bool(self.news_api_key),
                "news_api_key_masked": _mask_secret(self.news_api_key),
                "mongo_uri_set": bool(self.mongo_uri),
                "neo4j_password_set": bool(self.neo4j_password),
            },
        }


_settings: RobinSettings | None = None


def get_settings() -> RobinSettings:
    global _settings
    if _settings is None:
        _settings = RobinSettings.load()
    return _settings


def reload_settings() -> RobinSettings:
    global _settings
    _settings = RobinSettings.load()
    return _settings


def update_env_settings(updates: dict[str, Any]) -> RobinSettings:
    """Persist allowed settings to .env and reload runtime settings."""
    allowed_map = {
        "user_name": "USER_NAME",
        "user_college": "USER_COLLEGE",
        "user_grad_year": "USER_GRAD_YEAR",
        "user_interests": "USER_INTERESTS",
        "user_vision": "USER_VISION",
        "user_stack": "USER_STACK",
        "robin_name": "ROBIN_NAME",
        "robin_role": "ROBIN_ROLE",
        "robin_personality": "ROBIN_PERSONALITY",
        "robin_mentor_areas": "ROBIN_MENTOR_AREAS",
        "qdrant_url": "QDRANT_URL",
        "ollama_base_url": "OLLAMA_BASE_URL",
        "router_model": "ROUTER_MODEL",
        "rewrite_model": "REWRITE_MODEL",
        "local_oracle_model": "LOCAL_ORACLE_MODEL",
        "gemini_model": "GEMINI_MODEL",
        "embed_model": "EMBED_MODEL",
        "memory_llm_model": "MEMORY_LLM_MODEL",
        "disable_memory_saves": "DISABLE_MEMORY_SAVES",
        "gemini_keys": "GEMINI_KEYS",
        "news_api_key": "NEWS_API_KEY",
    }

    if not ENV_PATH.exists():
        ENV_PATH.touch()

    for field_name, value in updates.items():
        if value is None or field_name not in allowed_map:
            continue
        env_key = allowed_map[field_name]
        if isinstance(value, bool):
            str_val = "true" if value else "false"
        elif isinstance(value, list):
            str_val = ",".join(str(x).strip() for x in value if str(x).strip())
        else:
            str_val = str(value).strip()
        os.environ[env_key] = str_val
        set_key(str(ENV_PATH), env_key, str_val, quote_mode="always")

    return reload_settings()
