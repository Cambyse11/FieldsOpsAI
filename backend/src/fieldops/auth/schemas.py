import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fieldops.auth.permissions import ROLE_PERMISSIONS, Clearance, Permission, Role


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)  # upper bound: hashing cost / DoS

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    clearance: Clearance


class SessionInfo(BaseModel):
    user: UserProfile
    permissions: list[Permission]

    @classmethod
    def for_user(cls, user: object) -> SessionInfo:
        profile = UserProfile.model_validate(user)
        return cls(user=profile, permissions=sorted(ROLE_PERMISSIONS[profile.role]))
