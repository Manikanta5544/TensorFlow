from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from src.auth.domain.entities import UserRole

# Passwords that appear at the top of every breach list. Not a substitute for a
# breached-password service, but it stops the worst choices cheaply and offline.
_COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password12",
        "password123",
        "password1234",
        "passw0rd123",
        "qwerty123",
        "qwertyuiop",
        "1234567890",
        "123456789a",
        "iloveyou12",
        "letmein123",
        "welcome123",
        "admin12345",
        "changeme123",
        "abc1234567",
        "111111111111",
        "000000000000",
    }
)


def validate_password_strength(password: str, *, email: str | None = None) -> str:
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    if len(password.encode()) > 72:  # bcrypt's hard limit
        raise ValueError("password must be at most 72 bytes")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or len(set(lowered)) < 4:
        raise ValueError("password is too common or too repetitive")
    if email:
        local = email.split("@", 1)[0].lower()
        if len(local) >= 4 and local in lowered:
            raise ValueError("password must not contain your email name")
    return password


class RegisterRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    email: EmailStr
    password: str = Field(max_length=200)  # length rules live in validate_password_strength
    full_name: str = Field(min_length=2, max_length=255)
    role: UserRole
    company_name: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_recruiter_company(self) -> "RegisterRequest":
        validate_password_strength(self.password, email=str(self.email))
        if self.role == UserRole.RECRUITER and not self.company_name:
            raise ValueError("company_name is required when role is 'recruiter'")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    email: EmailStr
    password: str = Field(min_length=1)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: UUID
    email: str
    full_name: str
    role: UserRole
    company_name: str | None = None


class AuthResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    user: UserResponse
    access_token: str
    token_type: str = "bearer"
