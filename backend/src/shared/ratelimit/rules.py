"""Named rate-limit rules, built from settings at call time so they can be tuned
per environment (and overridden in tests) without code changes."""

from src.shared.config.settings import get_settings
from src.shared.ratelimit.limiter import Rule


def login_per_ip() -> Rule:
    return Rule("login_ip", get_settings().RATE_LIMIT_LOGIN_PER_IP_PER_5MIN, 300)


def login_failures_per_ip_email() -> Rule:
    return Rule("login_fail_ip_email", get_settings().RATE_LIMIT_LOGIN_FAILURES_PER_IP_EMAIL_PER_15MIN, 900)


def login_failures_per_email() -> Rule:
    return Rule("login_fail_email", get_settings().RATE_LIMIT_LOGIN_FAILURES_PER_EMAIL_PER_HOUR, 3600)


def register_per_ip() -> Rule:
    return Rule("register_ip", get_settings().RATE_LIMIT_REGISTER_PER_IP_PER_HOUR, 3600)


def jobs_per_user() -> Rule:
    return Rule("jobs_user", get_settings().RATE_LIMIT_JOBS_PER_USER_PER_HOUR, 3600)


def applications_per_user() -> Rule:
    return Rule("applications_user", get_settings().RATE_LIMIT_APPLICATIONS_PER_USER_PER_HOUR, 3600)
