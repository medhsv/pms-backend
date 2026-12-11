import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import asyncpg
from fastapi import HTTPException
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.core.config import settings
from app.modules.auth.schemas import UserOut

REQUIRED_PROFILE_FIELDS = ("first_name", "last_name", "date_of_birth", "mobile_number")
OTP_EXPIRY_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60


def row_to_user_out(row: asyncpg.Record) -> UserOut:
    data = dict(row)
    return UserOut(
        id=str(data["id"]),
        email=data["email"],
        first_name=data["first_name"],
        middle_name=data["middle_name"],
        last_name=data["last_name"],
        date_of_birth=data["date_of_birth"],
        mobile_number=data["mobile_number"],
        role=data["role"],
    )


def is_profile_complete(row: asyncpg.Record) -> bool:
    return all(row[field] is not None for field in REQUIRED_PROFILE_FIELDS)


def verify_google_id_token(token: str) -> dict:
    try:
        return google_id_token.verify_oauth2_token(
            token, google_requests.Request(), audience=settings.google_client_id
        )
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid Google token")


async def upsert_google_user(conn: asyncpg.Connection, claims: dict) -> asyncpg.Record:
    google_sub = claims["sub"]
    email = claims["email"]
    given_name = claims.get("given_name")
    family_name = claims.get("family_name")

    row = await conn.fetchrow(
        "SELECT * FROM users WHERE google_sub = $1 OR email = $2", google_sub, email
    )
    if row is None:
        row = await conn.fetchrow(
            """
            INSERT INTO users (email, first_name, last_name, google_sub)
            VALUES ($1, $2, $3, $4)
            RETURNING *
            """,
            email,
            given_name,
            family_name,
            google_sub,
        )
    else:
        row = await conn.fetchrow(
            """
            UPDATE users SET
                google_sub = COALESCE(google_sub, $2),
                first_name = COALESCE(first_name, $3),
                last_name = COALESCE(last_name, $4)
            WHERE id = $1
            RETURNING *
            """,
            row["id"],
            google_sub,
            given_name,
            family_name,
        )
    return row


def _generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _hash_otp(otp: str) -> str:
    return hashlib.sha256(otp.encode()).hexdigest()


async def request_email_otp(conn: asyncpg.Connection, email: str) -> str:
    recent = await conn.fetchrow(
        """
        SELECT created_at FROM email_otps
        WHERE email = $1 AND consumed_at IS NULL
        ORDER BY created_at DESC LIMIT 1
        """,
        email,
    )
    if recent is not None:
        elapsed = datetime.now(timezone.utc) - recent["created_at"]
        if elapsed < timedelta(seconds=OTP_RESEND_COOLDOWN_SECONDS):
            raise HTTPException(status_code=429, detail="OTP already sent recently, try again shortly")

    otp = _generate_otp()
    await conn.execute(
        """
        INSERT INTO email_otps (email, otp_hash, expires_at)
        VALUES ($1, $2, $3)
        """,
        email,
        _hash_otp(otp),
        datetime.now(timezone.utc) + timedelta(minutes=OTP_EXPIRY_MINUTES),
    )
    return otp


async def send_otp_email(email: str, otp: str) -> None:
    if not settings.smtp_host:
        print(f"[dev] OTP for {email}: {otp}")
        return

    from fastapi_mail import ConnectionConfig, FastMail, MessageSchema, MessageType

    conf = ConnectionConfig(
        MAIL_USERNAME=settings.smtp_user,
        MAIL_PASSWORD=settings.smtp_password,
        MAIL_FROM=settings.smtp_from,
        MAIL_PORT=settings.smtp_port,
        MAIL_SERVER=settings.smtp_host,
        MAIL_STARTTLS=True,
        MAIL_SSL_TLS=False,
        USE_CREDENTIALS=True,
    )
    message = MessageSchema(
        subject="Your PMS login code",
        recipients=[email],
        body=f"Your login code is {otp}. It expires in {OTP_EXPIRY_MINUTES} minutes.",
        subtype=MessageType.plain,
    )
    await FastMail(conf).send_message(message)


async def verify_email_otp(conn: asyncpg.Connection, email: str, otp: str) -> asyncpg.Record:
    record = await conn.fetchrow(
        """
        SELECT * FROM email_otps
        WHERE email = $1 AND consumed_at IS NULL
        ORDER BY created_at DESC LIMIT 1
        """,
        email,
    )
    if record is None:
        raise HTTPException(status_code=400, detail="No OTP requested for this email")
    if record["expires_at"] < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="OTP expired, request a new one")
    if record["attempts"] >= OTP_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many attempts, request a new OTP")

    if record["otp_hash"] != _hash_otp(otp):
        await conn.execute(
            "UPDATE email_otps SET attempts = attempts + 1 WHERE id = $1", record["id"]
        )
        raise HTTPException(status_code=401, detail="Invalid OTP")

    await conn.execute(
        "UPDATE email_otps SET consumed_at = now() WHERE id = $1", record["id"]
    )

    user_row = await conn.fetchrow("SELECT * FROM users WHERE email = $1", email)
    if user_row is None:
        user_row = await conn.fetchrow(
            "INSERT INTO users (email) VALUES ($1) RETURNING *", email
        )
    return user_row


async def update_profile(
    conn: asyncpg.Connection,
    user_id: str,
    first_name: str,
    middle_name: str | None,
    last_name: str,
    date_of_birth,
    mobile_number: str,
) -> asyncpg.Record:
    return await conn.fetchrow(
        """
        UPDATE users SET
            first_name = $2,
            middle_name = $3,
            last_name = $4,
            date_of_birth = $5,
            mobile_number = $6
        WHERE id = $1
        RETURNING *
        """,
        user_id,
        first_name,
        middle_name,
        last_name,
        date_of_birth,
        mobile_number,
    )


async def get_user_by_id(conn: asyncpg.Connection, user_id: str) -> asyncpg.Record | None:
    return await conn.fetchrow("SELECT * FROM users WHERE id = $1", user_id)
