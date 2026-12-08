import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.ai.application.prompts import build_job_description_prompt
from src.ai.domain.entities import AIRequest, AIRequestType
from src.ai.infrastructure.factory import get_llm_provider
from src.shared.config.settings import get_settings
from src.shared.exceptions.exceptions import RateLimitedError

logger = logging.getLogger("tensorflow.ai")


class AIService:
    """
    AIFacade -> PromptFactory -> LLMProvider -> persisted audit record.
    """

    def __init__(self, db: Session):
        self.db = db
        self.provider = get_llm_provider()

    def _enforce_quota(self, requester_id: UUID) -> None:
        """Daily caps per user and overall, so open signup cannot drain the LLM key."""
        cfg = get_settings()
        since = datetime.now(UTC) - timedelta(hours=24)
        base = select(func.count()).select_from(AIRequest).where(AIRequest.created_at >= since)
        if (self.db.scalar(base) or 0) >= cfg.AI_DAILY_LIMIT_GLOBAL:
            raise RateLimitedError("The AI assistant has reached its daily limit. Try again tomorrow.")
        if (
            self.db.scalar(base.where(AIRequest.requester_id == requester_id)) or 0
        ) >= cfg.AI_DAILY_LIMIT_PER_USER:
            raise RateLimitedError("Daily AI generation limit reached for your account.")

    def generate_job_description(
        self, *, requester_id: UUID, role_title: str, experience_level: str, key_skills: list[str]
    ) -> str:
        self._enforce_quota(requester_id)
        request = build_job_description_prompt(
            role_title=role_title, experience_level=experience_level, key_skills=key_skills
        )

        audit = AIRequest(
            requester_id=requester_id,
            request_type=AIRequestType.JOB_DESCRIPTION,
            provider="pending",
            model="pending",
            succeeded=False,
        )

        try:
            result = self.provider.complete(request)
            audit.provider = result.provider
            audit.model = result.model
            audit.succeeded = True
            return result.text
        except Exception:
            audit.succeeded = False
            raise
        finally:
            self.db.add(audit)
            self.db.commit()
            logger.info(
                "ai_request_recorded",
                extra={
                    "extra_fields": {
                        "type": AIRequestType.JOB_DESCRIPTION.value,
                        "succeeded": audit.succeeded,
                    }
                },
            )
