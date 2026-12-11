"""``GET /api/users``: find people for the launch member picker (S16b).

Any signed-in person may search. The answer is a name and role labels; the email is for an administrator only
(``user:admin``) and a search by anyone else matches names, not addresses.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from gtm_studio.api.deps import DirectoryServiceDep
from gtm_studio.api.schemas.users import UserResponse
from gtm_studio.auth.deps import current_actor
from gtm_studio.domain.identity import Actor
from gtm_studio.services.directory import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserResponse])
def search_users(
    actor: Annotated[Actor, Depends(current_actor)],
    directory: DirectoryServiceDep,
    q: Annotated[str, Query(max_length=100, description="Part of a name.")] = "",
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> list[UserResponse]:
    """Active users whose name contains `q`, ordered by name. With no `q`, the first `limit` users."""
    return [UserResponse.from_entry(entry) for entry in directory.search(actor, q, limit)]
