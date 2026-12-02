"""User administration (ADMIN only)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from fieldops.api.deps import SessionDep
from fieldops.api.pagination import Page, PageParams, page_params
from fieldops.auth.dependencies import require
from fieldops.auth.permissions import Clearance, Permission, Role, default_clearance
from fieldops.auth.schemas import UserProfile
from fieldops.core.errors import ConflictError, NotFoundError
from fieldops.core.security import hash_password
from fieldops.modules.audit.service import record_audit
from fieldops.modules.users.models import User

router = APIRouter(prefix="/users", tags=["users"])
Admin = Annotated[User, Depends(require(Permission.USERS_MANAGE))]

MIN_PASSWORD_LENGTH = 12


class UserOut(UserProfile):
    is_active: bool


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=1, max_length=120)
    role: Role
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserUpdate(BaseModel):
    role: Role | None = None
    clearance: Clearance | None = None
    is_active: bool | None = None


@router.get("", response_model=Page[UserOut])
async def list_users(
    _: Admin, session: SessionDep, page: Annotated[PageParams, Depends(page_params)]
) -> Page[UserOut]:
    total = await session.scalar(select(func.count()).select_from(User)) or 0
    users = await session.scalars(
        select(User).order_by(User.email).limit(page.limit).offset(page.offset)
    )
    items = [UserOut.model_validate(u, from_attributes=True) for u in users]
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(payload: UserCreate, admin: Admin, session: SessionDep) -> UserOut:
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        clearance=default_clearance(payload.role),
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise ConflictError("A user with this email already exists.") from None
    record_audit(
        session,
        action="user.created",
        actor_user_id=admin.id,
        resource_type="user",
        resource_id=str(user.id),
        details={"role": payload.role.value},
    )
    await session.commit()
    return UserOut.model_validate(user, from_attributes=True)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID, payload: UserUpdate, admin: Admin, session: SessionDep
) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("User does not exist.")
    if user.id == admin.id and (
        (payload.role is not None and payload.role is not Role.ADMIN) or payload.is_active is False
    ):
        raise ConflictError("Administrators cannot demote or deactivate themselves.")
    changes = payload.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(user, field, value)
    record_audit(
        session,
        action="user.updated",
        actor_user_id=admin.id,
        resource_type="user",
        resource_id=str(user.id),
        details={k: str(v) for k, v in changes.items()},
    )
    await session.commit()
    return UserOut.model_validate(user, from_attributes=True)
