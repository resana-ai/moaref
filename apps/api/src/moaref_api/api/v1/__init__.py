"""Public API v1: one router per resource (product doc §6).

Every operation documents the standard RFC 9457 problems; routes that take ``If-Match`` add
``problem_responses(412, 428)``.
"""

from fastapi import APIRouter

from moaref_api.api.v1 import (
    ats,
    bot,
    jobs,
    me,
    members,
    programs,
    public,
    referrals,
    reports,
    rewards,
    service,
    settings,
)
from moaref_api.errors import STANDARD_ERRORS, Problem, problem_responses
from moaref_api.idempotency import IdempotentRoute

router = APIRouter(route_class=IdempotentRoute, responses=problem_responses(*STANDARD_ERRORS))
for module in (
    me,
    programs,
    jobs,
    members,
    referrals,
    rewards,
    ats,
    reports,
    settings,
    bot,
    public,
    service,
):
    router.include_router(module.router)


@router.api_route(
    "/{path:path}/",
    methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def empty_id(path: str) -> None:
    """``/v1/jobs/`` names a job with an empty id: not found, where Starlette would redirect it to
    the list (another operation, answering 200 with a page or 405)."""
    raise Problem(404, "not-found", "Not found")


internal = service.internal
