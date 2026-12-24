"""Exercise a manual referral workflow using a real Moaref owner in a test organisation."""

from secrets import token_hex

import httpx

from moaref_api.services.common import today_tehran


async def advance_to_probation(
    client: httpx.AsyncClient, referral_id: str, member: httpx.AsyncClient
) -> None:
    """An employee refers someone and a separate owner moves the referral to hired."""

    async def move(
        path: str, body: dict[str, str], expected: int = 200, actor: httpx.AsyncClient = client
    ) -> dict[str, object]:
        result = await actor.post(
            "/v1/" + path, json=body, headers={"Idempotency-Key": token_hex(16)}
        )
        if result.status_code != expected:
            raise RuntimeError(
                f"{path.split('/')[-1]} expected {expected}, got {result.status_code}"
            )
        return dict(result.json())

    await move(
        f"me/referrals/{referral_id}/relationship",
        {"relationship": "former_colleague"},
        actor=member,
    )
    path = f"referrals/{referral_id}/status"
    for status in ("in_review", "interviewing"):
        await move(path, {"status": status})
    await move(path, {"status": "hired"}, expected=422)
    hired = await move(path, {"status": "hired", "hire_date": today_tehran().isoformat()})
    reward = hired.get("reward")
    if not isinstance(reward, dict) or reward.get("status") != "pending_probation":
        raise RuntimeError("Hiring did not start the probation period")
    print("Verified referral, interview, hire-date validation and pending probation reward")
