"""Self-service API tokens: `/users/me/api-tokens`."""

import uuid
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field

from fieldops.api.deps import SessionDep
from fieldops.auth import api_tokens
from fieldops.auth.dependencies import CurrentUser, authenticated_with_api_token, require
from fieldops.auth.permissions import Permission
from fieldops.core.errors import PermissionDeniedError
from fieldops.modules.users.models import User

router = APIRouter(prefix="/users/me/api-tokens", tags=["api-tokens"])
McpUser = Annotated[User, Depends(require(Permission.MCP_USE))]

DEFAULT_TTL_DAYS = 90
MAX_TTL_DAYS = 365


class ApiTokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    expires_in_days: int = Field(default=DEFAULT_TTL_DAYS, ge=1, le=MAX_TTL_DAYS)


class ApiTokenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiTokenIssued(ApiTokenOut):
    token: str = Field(description="Shown once. Store it in a secret manager.")


@router.post("", response_model=ApiTokenIssued, status_code=status.HTTP_201_CREATED)
async def create_token(
    payload: ApiTokenCreate, request: Request, user: McpUser, session: SessionDep
) -> ApiTokenIssued:
    # A leaked token must not be able to mint more tokens: creation needs a signed-in session.
    if authenticated_with_api_token(request):
        raise PermissionDeniedError("API tokens can only be created from a signed-in session.")
    issued = await api_tokens.issue(
        session, user, payload.name, timedelta(days=payload.expires_in_days)
    )
    return ApiTokenIssued(
        **ApiTokenOut.model_validate(issued.token).model_dump(), token=issued.secret
    )


@router.get("", response_model=list[ApiTokenOut])
async def list_tokens(user: CurrentUser, session: SessionDep) -> list[ApiTokenOut]:
    return [ApiTokenOut.model_validate(t) for t in await api_tokens.list_tokens(session, user)]


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(token_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    await api_tokens.revoke(session, user, token_id)
