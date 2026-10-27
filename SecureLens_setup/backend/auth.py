"""
로그인 · 화면 권한 (8주차)

- 계정 = dataset_hanbit/policy/users.csv 의 사번(user_id) + password_hash 열
- 비밀번호는 평문으로 저장하지 않고 pbkdf2-sha256 해시만 users.csv 에 둔다 (tools/set_user_passwords.py 가 생성)
- config.ADMIN_DEPARTMENTS 부서 소속이면 관리자, 그 외는 일반 직원
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

import config
from backend import risk_engine


def hash_password(password: str, salt: str | None = None, iterations: int | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    iterations = iterations or config.PASSWORD_HASH_ITERATIONS
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def check_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, _ = stored.split("$")
    except (AttributeError, ValueError):
        return False
    if algo != "pbkdf2_sha256":
        return False
    return hmac.compare_digest(hash_password(password, salt, int(iterations)), stored)


def is_admin(user: dict | None) -> bool:
    return bool(user) and user.get("department") in config.ADMIN_DEPARTMENTS


def authenticate(user_id: str, password: str) -> dict | None:
    """사번·비밀번호가 맞으면 사용자 정보(users.csv 한 줄)를, 아니면 None."""
    user = risk_engine.users().get((user_id or "").strip())
    if not user or not check_password(password or "", user.get("password_hash", "")):
        return None
    return user
