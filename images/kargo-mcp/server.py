"""kargo-mcp: re-promote Kargo Freight for Hermes Agent, through Kargo's own API.

Why this exists (2026-12-28): Hermes re-promoted a Stage by creating a
Promotion with kubernetes-mcp's `resources_create_or_update`. That tool writes
by server-side apply, a PATCH to a name the caller picks. Kargo's defaulting
webhook always renames a new Promotion to `<stage>.<ulid>.<freight[:7]>`, but
the API server stores an applied object under the URL name, so the controller
never found it and the Stage blocked behind it. Kargo's API server creates
Promotions the way the CLI and UI do (a plain create, plus the target-aware
and availability checks), so this server calls that and nothing else.

  stage_status      what a Stage runs now and how its last Promotion ended (readOnlyHint)
  available_freight Freight the Stage may take, newest first             (readOnlyHint)
  promote           promote one Freight to one Stage                      (no hint)

promote refuses a Freight older than the one the Stage already has: that is a
downgrade, which only James decides (he can run `kargo promote` himself).
Re-promoting the same Freight, the usual fix for a Stage stopped by a
transient error, and moving to newer Freight both go through.

Identity: the pod's own projected ServiceAccount token. Kargo's API verifies it
with a TokenReview and authorizes each call with SubjectAccessReviews, so what
this server can do is exactly the ClusterRole `kargo-mcp`: read Kargo objects,
create Promotions, and the `promote` verb on Stages. The token is re-read on
every call because the kubelet rotates it.

Environment:
  KARGO_API_URL      e.g. http://kargo-api.kargo.svc.cluster.local (required)
  KARGO_PROJECTS     comma-separated Projects this server may touch
  TOKEN_FILE         default: the pod's projected ServiceAccount token
  MCP_ALLOWED_HOSTS  comma-separated Host headers to accept
"""

from __future__ import annotations

import os
from datetime import datetime
from urllib.parse import quote

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations

API_URL = os.environ.get("KARGO_API_URL", "").rstrip("/")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/token")
PROJECTS = [p.strip() for p in os.environ.get("KARGO_PROJECTS", "").split(",") if p.strip()]
TIMEOUT = 30.0


def _project(project: str) -> str:
    if project not in PROJECTS:
        raise ToolError(f"unknown Project {project!r}; Kargo Projects here: {', '.join(PROJECTS)}")
    return project


def _call(method: str, path: str, **kwargs) -> dict:
    if not API_URL:
        raise ToolError("KARGO_API_URL is not set")
    with open(TOKEN_FILE, encoding="utf-8") as f:
        token = f.read().strip()
    try:
        resp = httpx.request(
            method,
            f"{API_URL}/v1beta1{path}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=TIMEOUT,
            **kwargs,
        )
    except httpx.HTTPError as e:
        raise ToolError(f"Kargo API unreachable: {e}") from e
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("error") or resp.text
        except ValueError:
            detail = resp.text
        raise ToolError(f"Kargo API {resp.status_code}: {str(detail)[:2000]}")
    return resp.json() if resp.content else {}


def _seg(name: str) -> str:
    return quote(name, safe="")


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _artifacts(freight: dict) -> dict:
    """What a Freight carries, in a form short enough to read."""
    return {
        "images": [f"{i.get('repoURL')}:{i.get('tag')}" for i in freight.get("images") or []],
        "charts": [
            f"{c.get('repoURL')}{'/' + c['name'] if c.get('name') else ''}:{c.get('version')}"
            for c in freight.get("charts") or []
        ],
        "commits": [f"{c.get('repoURL')}@{c.get('tag') or c.get('id', '')[:12]}" for c in freight.get("commits") or []],
    }


def _freight_summary(freight: dict) -> dict:
    meta = freight.get("metadata") or {}
    status = freight.get("status") or {}
    return {
        "name": meta.get("name"),
        "alias": freight.get("alias") or (meta.get("labels") or {}).get("kargo.akuity.io/alias"),
        "created": meta.get("creationTimestamp"),
        "warehouse": (freight.get("origin") or {}).get("name"),
        **_artifacts(freight),
        "verified_in": sorted((status.get("verifiedIn") or {}).keys()),
    }


def _current_freight_names(stage: dict) -> list[str]:
    history = (stage.get("status") or {}).get("freightHistory") or []
    if not history:
        return []
    items = (history[0] or {}).get("items") or {}
    return [ref.get("name") for ref in items.values() if ref.get("name")]


READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
PROMOTE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)

mcp = MCPServer(
    "kargo",
    instructions=(
        "Kargo, the repo's version-bump bot, through its own API. stage_status shows what a Stage "
        "runs and how its last Promotion ended; available_freight lists what it may take; promote "
        "creates a Promotion the way the Kargo CLI does. Re-promote the Freight a Stage last tried; "
        "an older Freight is a downgrade and is refused."
    ),
)


@mcp.tool(annotations=READ_ONLY)
def stage_status(project: str, stage: str) -> dict:
    """A Stage's current Freight, its last Promotion (name, phase, message, Freight)
    and its conditions. Projects: addons, promises, workloads."""
    s = _call("GET", f"/projects/{_seg(_project(project))}/stages/{_seg(stage)}")
    status = s.get("status") or {}
    last = status.get("lastPromotion") or {}
    last_status = last.get("status") or {}
    return {
        "stage": stage,
        "project": project,
        "current_freight": _current_freight_names(s),
        "last_promotion": {
            "name": last.get("name"),
            "freight": (last.get("freight") or {}).get("name"),
            "phase": last_status.get("phase"),
            "message": last_status.get("message"),
            "finished": last.get("finishedAt"),
        },
        "health": (status.get("health") or {}).get("status"),
        "conditions": [
            {k: c.get(k) for k in ("type", "status", "reason", "message")}
            for c in status.get("conditions") or []
        ],
    }


@mcp.tool(annotations=READ_ONLY)
def available_freight(project: str, stage: str, limit: int = 10) -> dict:
    """Freight this Stage may be promoted to, newest first, with the image tags,
    chart versions and commits each one carries."""
    data = _call(
        "GET",
        f"/projects/{_seg(_project(project))}/freight",
        params={"stage": stage, "orderBy": "first_seen"},
    )
    items: list[dict] = []
    for group in (data.get("groups") or {}).values():
        items.extend(group.get("items") or [])
    items.sort(key=lambda f: (f.get("metadata") or {}).get("creationTimestamp") or "", reverse=True)
    limit = max(1, min(int(limit), 50))
    return {"stage": stage, "project": project, "freight": [_freight_summary(f) for f in items[:limit]]}


@mcp.tool(annotations=PROMOTE)
def promote(project: str, stage: str, freight: str) -> dict:
    """Promote one Freight (name or alias) to one Stage, as `kargo promote` does.
    Use it to re-promote the Freight a Stage last tried after a transient failure,
    or to move a Stage to newer Freight. Refused for Freight older than what the
    Stage already has (a downgrade: James decides those)."""
    project = _project(project)
    p, s = _seg(project), _seg(stage)
    target = _call("GET", f"/projects/{p}/freight/{_seg(freight)}")
    target_name = (target.get("metadata") or {}).get("name") or freight
    target_created = _ts((target.get("metadata") or {}).get("creationTimestamp"))

    stage_obj = _call("GET", f"/projects/{p}/stages/{s}")
    for current in _current_freight_names(stage_obj):
        if current == target_name:
            continue
        cur = _call("GET", f"/projects/{p}/freight/{_seg(current)}")
        cur_created = _ts((cur.get("metadata") or {}).get("creationTimestamp"))
        if target_created and cur_created and target_created < cur_created:
            raise ToolError(
                f"refused: Freight {target_name} is older than {current}, which Stage {stage} "
                "already has. That is a downgrade; tell James, who can run "
                f"`kargo promote --project {project} --stage {stage} --freight {target_name}`."
            )

    created = _call("POST", f"/projects/{p}/stages/{s}/promotions", json={"freight": target_name})
    meta = created.get("metadata") or {}
    return {
        "kind": created.get("kind") or "Promotion",
        "name": meta.get("name"),
        "namespace": meta.get("namespace") or project,
        "stage": stage,
        "freight": target_name,
        **_artifacts(target),
    }


def _allowed_hosts() -> list[str]:
    raw = os.environ.get("MCP_ALLOWED_HOSTS", "")
    return [h.strip() for h in raw.split(",") if h.strip()]


def main() -> None:
    hosts = _allowed_hosts()
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts)
        if hosts
        else None
    )
    mcp.run(
        "streamable-http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        stateless_http=True,
        transport_security=security,
    )


if __name__ == "__main__":
    main()
