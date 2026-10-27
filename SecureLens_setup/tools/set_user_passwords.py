"""
users.csv 에 로그인 비밀번호(password_hash 열)를 붙인다 (8주차)

    python tools/set_user_passwords.py            # 비밀번호 없는 사용자만 새로 발급
    python tools/set_user_passwords.py --reset    # 전원 새로 발급

- users.csv 에는 해시만 저장하고, 시연용 평문 목록은 config.DEMO_ACCOUNTS_PATH (demo_accounts.csv) 에 남긴다
- demo_accounts.csv 에 이미 있는 비밀번호는 그대로 다시 쓴다 → data_gen/build.py 로 users.csv 를 다시 만든 뒤 실행해도 비밀번호 유지
"""
import csv
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from backend.auth import hash_password, is_admin  # noqa: E402

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"   # 헷갈리는 글자(i l o 0 1) 제외


def new_password() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(8))


def main(reset: bool = False) -> None:
    with open(config.USERS_PATH, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = list(reader.fieldnames), list(reader)
    if "password_hash" not in fields:
        fields.append("password_hash")

    known = {}
    if config.DEMO_ACCOUNTS_PATH.exists() and not reset:
        with open(config.DEMO_ACCOUNTS_PATH, encoding="utf-8-sig", newline="") as f:
            known = {r["user_id"]: r["password"] for r in csv.DictReader(f)}

    accounts = []
    for r in rows:
        pw = known.get(r["user_id"]) or new_password()
        if reset or not r.get("password_hash") or r["user_id"] not in known:
            r["password_hash"] = hash_password(pw)
        accounts.append({"user_id": r["user_id"], "성명": r["성명"], "department": r["department"],
                         "role": r["role"], "화면": "관리자" if is_admin(r) else "직원", "password": pw})

    with open(config.USERS_PATH, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    accounts.sort(key=lambda a: (a["화면"] != "관리자", a["user_id"]))
    with open(config.DEMO_ACCOUNTS_PATH, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(accounts[0]))
        w.writeheader()
        w.writerows(accounts)
    admins = sum(a["화면"] == "관리자" for a in accounts)
    print(f"{len(accounts)}명 비밀번호 설정 (관리자 {admins}명) → {config.USERS_PATH.name} password_hash 열, "
          f"시연용 목록 {config.DEMO_ACCOUNTS_PATH}")


if __name__ == "__main__":
    main(reset="--reset" in sys.argv)
