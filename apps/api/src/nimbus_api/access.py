"""Single source of truth for Nimbus persona-to-document access rules."""

import os
import re
from typing import Any, Literal

DEFAULT_TENANT = "nimbus-cloud"
GUEST_DEFAULT_TENANT = "wix"
TENANT_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")

Persona = Literal["guest", "R1", "R2"]

PERSONA_ACCESS: dict[Persona, tuple[list[str], list[str]]] = {
    "guest": (["public"], ["global"]),
    "R1": (["public", "internal"], ["global", "R1"]),
    "R2": (["public", "internal"], ["global", "R2"]),
}


def tenant_from_claims(claims: dict[str, Any] | None) -> str:
    """Read verified tenant claims or the configured public guest tenant."""
    if claims is None:
        return guest_tenant()
    tenant = claims.get("tenant_id")
    if not isinstance(tenant, str) or not TENANT_ID.fullmatch(tenant):
        raise ValueError("token claims do not establish a supported tenant")
    return tenant


def guest_tenant() -> str:
    tenant = os.getenv("NIMBUS_GUEST_TENANT", GUEST_DEFAULT_TENANT)
    if not TENANT_ID.fullmatch(tenant):
        raise ValueError("NIMBUS_GUEST_TENANT must be a valid tenant ID")
    return tenant


def persona_from_claims(claims: dict[str, Any] | None) -> Persona:
    """Map verified token claims to the one region persona they establish."""
    if claims is None:
        return "guest"
    region = claims.get("region")
    if region in {"R1", "R2"}:
        return region
    raise ValueError("token claims do not establish a supported region")


def can_see(persona: Persona, audience: str, region: str) -> bool:
    """Return whether this persona may retrieve the tagged document."""
    audiences, regions = PERSONA_ACCESS[persona]
    return audience in audiences and region in regions
