"""Shared environment and database connection configuration for Nimbus."""

import os
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import quote

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from nimbus_api.access import TENANT_ID

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
load_dotenv(REPOSITORY_ROOT / ".env")


RetrievalMode = Literal["keyword", "dense", "bm25", "hybrid"]
AnswerMode = Literal[
    "keyword",
    "dense",
    "bm25",
    "hybrid",
    "hybrid-article-score",
    "hybrid-title-tie",
    "hybrid-article-score-title-tie",
]
AnswerPrompt = Literal["grounded-regional", "grounded-public"]
RouterVersion = Literal["v1", "v2"]
AnswerSelection = Literal["5+siblings", "7-distinct"]
TenantTool = Literal["retrieve", "ticket_catalog", "draft_ticket", "assist_ticket", "submit_ticket"]
Weight = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Suggestion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class RetrievalWeights(ConfigModel):
    dense: Weight
    bm25: Weight

    @model_validator(mode="after")
    def check_weights(self) -> Self:
        if abs(self.dense + self.bm25 - 1) > 1e-9:
            raise ValueError("retrieval weights must sum to 1")
        return self


class RetrievalSettings(ConfigModel):
    known_issue_min_similarity: float | None = Field(default=None, ge=0, le=1)
    search_mode: RetrievalMode
    answer_mode: AnswerMode
    top_k: int = Field(ge=1, le=20)
    answer_max_tokens: int = Field(default=240, ge=1)
    answer_prompt: Literal["v1", "v2"] = "v1"
    hybrid_candidate_depth: int = Field(default=20, ge=1, le=40)
    query_rewrite: Literal["none", "rewrite", "fuse", "hyde"] = "none"
    hyde_model: str | None = None
    hyde_max_tokens: int = Field(default=96, ge=1)
    rerank: Literal["none", "bge-v2-m3", "minilm"] = "none"
    rerank_depth: int = Field(default=15, ge=1, le=40)
    rerank_token_cap: int = Field(default=256, ge=1, le=512)
    answer_selection: AnswerSelection = "5+siblings"
    weights: RetrievalWeights


class PromptSettings(ConfigModel):
    answer: AnswerPrompt
    router: RouterVersion = "v1"


class TicketRuleTopics(ConfigModel):
    payment_dispute: str = Field(min_length=1, max_length=64)
    security: str = Field(min_length=1, max_length=64)
    billing: str = Field(min_length=1, max_length=64)


class HomeTopic(ConfigModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]
    starter: Suggestion
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = (
        None
    )


class TenantConfig(ConfigModel):
    product_name: str
    suggestions: tuple[Suggestion, ...] | None = Field(default=None, max_length=3, strict=False)
    home_topics: tuple[HomeTopic, ...] | None = Field(default=None, max_length=8, strict=False)
    attribution: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] | None = (
        None
    )
    answer_flow: Literal["direct", "cascade", "agentic"] = "direct"
    retrieval: RetrievalSettings
    prompts: PromptSettings
    ticket_catalog: str | None
    ticket_rule_topics: TicketRuleTopics | None = None
    ticket_mode: Literal["agent", "single", "hybrid"] = "agent"
    enabled_tools: tuple[TenantTool, ...] = Field(strict=False)

    @model_validator(mode="after")
    def check_tools(self) -> Self:
        tools = set(self.enabled_tools)
        if len(tools) != len(self.enabled_tools):
            raise ValueError("enabled_tools contains duplicates")
        if tools - {"retrieve"} and (not self.ticket_catalog or "ticket_catalog" not in tools):
            raise ValueError("ticket tools require an enabled catalog")
        if tools.intersection({"assist_ticket", "submit_ticket"}) and "draft_ticket" not in tools:
            raise ValueError("ticket assistance and submission require drafting")
        return self


class TenantConfigError(RuntimeError):
    pass


def ticket_catalog_path(reference: str, root: Path = REPOSITORY_ROOT) -> Path:
    relative = Path(reference)
    directory = (root / "data/tickets").resolve()
    path = (root / relative).resolve()
    if (
        relative.is_absolute()
        or not path.is_relative_to(directory)
        or path.suffix not in {".yaml", ".yml"}
        or not path.is_file()
    ):
        raise TenantConfigError("Ticket catalog must refer to a YAML file inside data/tickets")
    return path


@lru_cache(maxsize=32)
def load_tenant_config(tenant_id: str, root: Path = REPOSITORY_ROOT) -> TenantConfig:
    if not TENANT_ID.fullmatch(tenant_id):
        raise TenantConfigError("Invalid tenant ID")
    path = root / "config/tenants" / f"{tenant_id}.yaml"
    try:
        settings = TenantConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        catalog_path = (
            ticket_catalog_path(settings.ticket_catalog, root)
            if settings.ticket_catalog is not None
            else None
        )
        if settings.ticket_rule_topics is not None:
            if catalog_path is None:
                raise ValueError("Ticket rule topics require a catalog")
            catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
            topic_ids = {topic["id"] for topic in catalog["topics"]}
            if not set(settings.ticket_rule_topics.model_dump().values()) <= topic_ids:
                raise ValueError("Ticket rule topics must exist in the catalog")
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        raise TenantConfigError(f"Invalid or missing config for tenant {tenant_id}") from error
    return settings


def database_url(environ: Mapping[str, str] | None = None) -> str:
    """Return a psycopg-compatible URL, safely encoding URL components.

    The individual POSTGRES settings are canonical when all are available. A
    standalone ``DATABASE_URL`` is supported as an override for environments
    that do not provide those settings, and its credentials must be percent-
    encoded. Building from components safely handles characters like ``@`` and
    ``/`` in a password.
    """
    settings = os.environ if environ is None else environ
    required = ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")
    if all(settings.get(key) for key in required):
        # Percent-encode each value independently; never interpolate raw credentials.
        user = quote(settings["POSTGRES_USER"], safe="")
        password = quote(settings["POSTGRES_PASSWORD"], safe="")
        database = quote(settings["POSTGRES_DB"], safe="")
        host = settings.get("POSTGRES_HOST", "localhost")
        port = settings.get("POSTGRES_PORT", "5432")
        return f"postgresql://{user}:{password}@{host}:{port}/{database}"

    configured_url = settings.get("DATABASE_URL")
    if configured_url:
        return configured_url.replace("postgresql+psycopg://", "postgresql://", 1)

    missing = [key for key in required if not settings.get(key)]
    raise RuntimeError(f"Missing database settings: {', '.join(missing)}")
