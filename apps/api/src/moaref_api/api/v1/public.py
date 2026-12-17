"""Candidate routes (product doc §6 "public candidate routes").

Landing pages need no sign-in; applying and confirming need Sign in with Resana (the candidate's
verified mobile). Invitation and status pages work with their single-use token; actions on the
status page also need an SMS code. Limits are stricter here: 20 requests a minute per IP hash and
token, and five form submissions an hour.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from moaref_api.api.v1.limits import PUBLIC, per_ip
from moaref_api.db import SessionMaker, tenant_session
from moaref_api.deps import PlatformDep, get_sessionmaker
from moaref_api.errors import Problem, problem_responses
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.referral import Referral
from moaref_api.ratelimit import counters, limit
from moaref_api.schemas.referrals import (
    ApplyIn,
    ApplyOut,
    CandidatePreferencesIn,
    CandidateStatusOut,
    DataRequestIn,
    DataRequestOut,
    InvitationConfirmIn,
    InvitationOut,
    LandingOut,
    OtpOut,
    OtpProof,
    ResumeUploadIn,
    ResumeUploadOut,
)
from moaref_api.security import CurrentPrincipal
from moaref_api.services import intake, privacy
from moaref_api.services.common import get_or_404

# 410 link-expired: a code or token that is unknown, expired or already used
router = APIRouter(
    prefix="/public",
    tags=["public"],
    dependencies=[PUBLIC],
    route_class=IdempotentRoute,
    responses=problem_responses(410),
)

Sessions = Annotated[SessionMaker, Depends(get_sessionmaker)]
SUBMITS = Depends(per_ip("public-submit", 5, 3600))
NO_STORE = {"Cache-Control": "no-store"}


class Ok(BaseModel):
    ok: bool = True


def _candidate(principal: CurrentPrincipal) -> str:
    if principal.is_agent:
        raise Problem(403, "requires-human", "Only a person can do this")
    return principal.sub


async def _token_limit(request: Request, token: str) -> None:
    await limit(counters(request), f"public-token:{token[:16]}", allowed=20, window_seconds=60)


@router.get(
    "/apply/{code}",
    summary="The referral page: job summary, who referred you (if allowed), consent",
)
async def landing(
    code: str, sessionmaker: Sessions, platform: PlatformDep, response: Response
) -> LandingOut:
    out = await intake.landing(sessionmaker, platform, code)
    # job summaries contain no personal data and may be cached briefly at the edge
    response.headers["Cache-Control"] = (
        "public, max-age=60" if out.referrer_name is None else "private, no-store"
    )
    return out


@router.post(
    "/apply/{code}/resume",
    summary="Upload URL for a résumé (kept 24 h unless you confirm); pre-fill",
)
async def resume(
    code: str,
    data: ResumeUploadIn,
    sessionmaker: Sessions,
    platform: PlatformDep,
    principal: CurrentPrincipal,
    response: Response,
) -> ResumeUploadOut:
    _candidate(principal)
    response.headers.update(NO_STORE)
    if data.file_id:  # second call, after the upload: pre-filled fields for the candidate to review
        tenant_id = await intake.link_tenant(sessionmaker, code)
        fields = await intake.pending_prefill(sessionmaker, platform, tenant_id, data.file_id)
        return ResumeUploadOut(file_id=data.file_id, fields=fields)
    if not (data.filename and data.content_type and data.size):
        raise Problem(
            422, "validation-error", "Invalid input", detail="filename, content_type and size"
        )
    file_id, upload = await intake.resume_upload(
        sessionmaker,
        platform,
        code,
        filename=data.filename,
        content_type=data.content_type,
        size=data.size,
    )
    return ResumeUploadOut(
        file_id=file_id, upload_url=upload.upload_url, expires_at=upload.expires_at
    )


@router.post(
    "/apply/{code}",
    summary="Apply with consent (after Sign in with Resana)",
    dependencies=[SUBMITS],
)
async def apply(
    code: str,
    data: ApplyIn,
    sessionmaker: Sessions,
    platform: PlatformDep,
    principal: CurrentPrincipal,
    response: Response,
) -> ApplyOut:
    response.headers.update(NO_STORE)
    return await intake.apply(sessionmaker, platform, _candidate(principal), code, data)


@router.post(
    "/invitations/{token}/resume",
    summary="Upload URL for a résumé before confirming an invitation (kept 24 h); pre-fill",
)
async def invitation_resume(
    token: str,
    data: ResumeUploadIn,
    request: Request,
    sessionmaker: Sessions,
    platform: PlatformDep,
    principal: CurrentPrincipal,
    response: Response,
) -> ResumeUploadOut:
    _candidate(principal)
    await _token_limit(request, token)
    response.headers.update(NO_STORE)
    if data.file_id:
        tenant_id = await intake.invite_tenant(sessionmaker, token)
        fields = await intake.pending_prefill(sessionmaker, platform, tenant_id, data.file_id)
        return ResumeUploadOut(file_id=data.file_id, fields=fields)
    if not (data.filename and data.content_type and data.size):
        raise Problem(
            422, "validation-error", "Invalid input", detail="filename, content_type and size"
        )
    file_id, upload = await intake.invitation_resume_upload(
        sessionmaker,
        platform,
        token,
        filename=data.filename,
        content_type=data.content_type,
        size=data.size,
    )
    return ResumeUploadOut(
        file_id=file_id, upload_url=upload.upload_url, expires_at=upload.expires_at
    )


@router.get("/invitations/{token}", summary="A direct referral invitation")
async def invitation(
    token: str, request: Request, sessionmaker: Sessions, platform: PlatformDep, response: Response
) -> InvitationOut:
    await _token_limit(request, token)
    response.headers.update(NO_STORE)
    return await intake.invitation(sessionmaker, platform, token)


@router.post("/invitations/{token}/confirm", summary="Confirm with consent", dependencies=[SUBMITS])
async def confirm_invitation(
    token: str,
    data: InvitationConfirmIn,
    request: Request,
    sessionmaker: Sessions,
    platform: PlatformDep,
    principal: CurrentPrincipal,
    response: Response,
) -> ApplyOut:
    await _token_limit(request, token)
    response.headers.update(NO_STORE)
    return await intake.confirm_invitation(
        sessionmaker, platform, _candidate(principal), token, data
    )


@router.post(
    "/invitations/{token}/decline",
    summary="«No, thanks»: your data is erased and this company won't message you for 12 months",
)
async def decline_invitation(token: str, request: Request, sessionmaker: Sessions) -> Ok:
    await _token_limit(request, token)
    await intake.decline_invitation(sessionmaker, token)
    return Ok()


@router.post("/invitations/{token}/report", summary="«I didn't want this message»")
async def report_invitation(token: str, request: Request, sessionmaker: Sessions) -> Ok:
    await _token_limit(request, token)
    await intake.decline_invitation(sessionmaker, token, unwanted=True)
    return Ok()


@router.get(
    "/referrals/{token}", summary="Your status page: what was shared, with whom, and the status"
)
async def status_page(
    token: str, request: Request, sessionmaker: Sessions, platform: PlatformDep, response: Response
) -> CandidateStatusOut:
    await _token_limit(request, token)
    response.headers.update(NO_STORE)
    return await intake.candidate_status(sessionmaker, platform, token)


@router.post(
    "/referrals/{token}/otp", summary="Send an SMS code before an action on the status page"
)
async def status_otp(
    token: str, request: Request, sessionmaker: Sessions, platform: PlatformDep
) -> OtpOut:
    await _token_limit(request, token)
    challenge = await intake.status_otp(sessionmaker, platform, token)
    return OtpOut(
        otp_id=challenge.id,
        expires_at=challenge.expires_at,
        destination_masked=challenge.destination_masked,
    )


@router.patch(
    "/referrals/{token}/preferences",
    summary="Whether the referrer sees the coarse status (SMS code)",
)
async def preferences(
    token: str,
    data: CandidatePreferencesIn,
    request: Request,
    sessionmaker: Sessions,
    platform: PlatformDep,
) -> CandidateStatusOut:
    await _token_limit(request, token)
    await intake.verify_action(platform, data.otp_id, data.code)
    tenant_id, referral_id = await intake.status_context(sessionmaker, token)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id, lock=True)
        referral.referrer_can_see_status = data.referrer_can_see_status
        referral.version += 1
    return await intake.candidate_status(sessionmaker, platform, token)


@router.post("/referrals/{token}/withdraw", summary="Withdraw (SMS code); the destination is told")
async def withdraw(
    token: str, data: OtpProof, request: Request, sessionmaker: Sessions, platform: PlatformDep
) -> CandidateStatusOut:
    await _token_limit(request, token)
    await intake.verify_action(platform, data.otp_id, data.code)
    tenant_id, referral_id = await intake.status_context(sessionmaker, token)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id, lock=True)
        await intake.withdraw(
            session, platform, referral, actor="candidate", reason="candidate_withdrew"
        )
    return await intake.candidate_status(sessionmaker, platform, token)


@router.post("/referrals/{token}/data-request", summary="Export or erase your data (SMS code)")
async def data_request(
    token: str,
    data: DataRequestIn,
    request: Request,
    sessionmaker: Sessions,
    platform: PlatformDep,
    response: Response,
) -> DataRequestOut:
    await _token_limit(request, token)
    await intake.verify_action(platform, data.otp_id, data.code)
    response.headers.update(NO_STORE)
    result: dict[str, Any] = await privacy.candidate_request(
        sessionmaker, platform, token, data.kind
    )
    return DataRequestOut(
        kind=data.kind, download_url=result.get("download_url"), erased=bool(result.get("erased"))
    )
