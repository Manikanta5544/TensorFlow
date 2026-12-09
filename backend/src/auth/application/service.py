import logging

from sqlalchemy.orm import Session

from src.auth.domain.entities import User, UserRole
from src.auth.infrastructure.repository_impl import SqlAlchemyUserRepository
from src.shared.exceptions.exceptions import ConflictError, UnauthorizedError
from src.shared.ratelimit import limiter, rules
from src.shared.security.security import (
    burn_password_check,
    create_access_token,
    hash_password,
    verify_password,
)

logger = logging.getLogger("tensorflow.auth")


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = SqlAlchemyUserRepository(db)

    def register(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        role: UserRole,
        company_name: str | None,
    ) -> tuple[User, str]:
        normalized_email = email.lower().strip()

        if self.repo.get_by_email(normalized_email):
            raise ConflictError("An account with this email already exists.", code="EMAIL_TAKEN")

        if role == UserRole.RECRUITER and not company_name:
            raise ConflictError("company_name is required for recruiter accounts.", code="COMPANY_REQUIRED")

        user = User(
            email=normalized_email,
            hashed_password=hash_password(password),
            full_name=full_name.strip(),
            role=role,
            company_name=company_name.strip() if company_name else None,
        )
        self.repo.add(user)
        self.db.commit()
        self.db.refresh(user)

        logger.info("user_registered", extra={"extra_fields": {"user_id": str(user.id), "role": role.value}})

        token = create_access_token(subject=user.id, role=user.role.value, token_version=user.token_version)
        return user, token

    def logout_everywhere(self, user: User) -> None:
        """Revoke every outstanding token for this user."""
        user.token_version += 1
        self.db.commit()
        logger.info("user_sessions_revoked", extra={"extra_fields": {"user_id": str(user.id)}})

    def login(self, *, email: str, password: str, client_ip: str = "unknown") -> tuple[User, str]:
        normalized_email = email.lower().strip()
        locked_msg = "Too many failed sign-in attempts. Please wait and try again later."

        # Order matters: cheap checks before the expensive bcrypt comparison, so
        # a flood of guesses cannot burn CPU once an identity is locked out.
        limiter.hit(self.db, rules.login_per_ip(), client_ip)
        limiter.check_blocked(
            self.db, rules.login_failures_per_ip_email(), client_ip, normalized_email, message=locked_msg
        )
        limiter.check_blocked(self.db, rules.login_failures_per_email(), normalized_email, message=locked_msg)

        user = self.repo.get_by_email(normalized_email)
        if user is None:
            burn_password_check(password)  # same cost as a real check: no timing oracle
            password_ok = False
        else:
            password_ok = verify_password(password, user.hashed_password)

        if user is None or not password_ok:
            limiter.hit(
                self.db, rules.login_failures_per_ip_email(), client_ip, normalized_email, message=locked_msg
            )
            limiter.hit(self.db, rules.login_failures_per_email(), normalized_email, message=locked_msg)
            raise UnauthorizedError("Invalid email or password.", code="INVALID_CREDENTIALS")

        if not user.is_active:
            raise UnauthorizedError("This account has been deactivated.", code="ACCOUNT_INACTIVE")

        logger.info("user_logged_in", extra={"extra_fields": {"user_id": str(user.id)}})

        token = create_access_token(subject=user.id, role=user.role.value, token_version=user.token_version)
        return user, token
