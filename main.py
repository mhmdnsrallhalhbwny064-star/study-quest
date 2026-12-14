import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from ai_service import AIProviderError, generate_study_reply
from bots import (
    answer_messages_callback,
    answer_telegram_callback,
    build_bot_reply,
    handle_admin_telegram_callback_rich,
    handle_admin_telegram_message,
    handle_admin_telegram_reply_to_message,
    log_bot_interaction,
    messages_bot_menu_markup,
    notify_admin_new_payment,
    notify_admin_new_ticket,
    notify_admin_new_user,
    build_users_csv_bytes,
    send_telegram_document,
    send_messages_bot_message,
    send_telegram_message,
    send_whatsapp_message,
    verify_whatsapp_signature,
)
from config import settings
from database import db_session, init_db, utc_now_iso

app = FastAPI(title="Study Quest 2.0 Backend API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS if settings.CORS_ORIGINS != ["*"] else ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


def _hash_secret(value: str) -> str:
    return hmac.new(
        settings.APP_SECRET.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return f"{salt}${dk}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, dk_hex = stored_hash.split("$", 1)
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return hmac.compare_digest(candidate, dk_hex)


def _normalize_identifier(raw: str) -> str:
    val = (raw or "").strip().lower()
    if len(val) < 4 or len(val) > 120:
        raise HTTPException(status_code=400, detail="أدخل رقم هاتف أو بريدًا إلكترونيًا صحيحًا.")
    return val


def _issue_session(conn, user_id: int, device_name: str = "") -> str:
    now = datetime.now(timezone.utc)
    if settings.SINGLE_DEVICE_ONLY:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    raw_token = secrets.token_urlsafe(32)
    session_exp = (now + timedelta(days=30)).isoformat()
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, device_name, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
        (_hash_secret(raw_token), user_id, device_name[:80], session_exp, utc_now_iso()),
    )
    return raw_token


def _write_audit(conn, actor: str, action: str, target: str = "", details: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_logs (actor, action, target, details, created_at) VALUES (?, ?, ?, ?, ?)",
        (actor, action, target, details[:300], utc_now_iso()),
    )


def _row_to_user_dict(row) -> dict:
    now = datetime.now(timezone.utc)
    plan = row["plan"]
    exp = row["subscription_expires_at"]
    if plan == "pro" and exp:
        try:
            if datetime.fromisoformat(exp) < now:
                plan = "free"
        except ValueError:
            pass
    trial_exp = row["trial_expires_at"] if "trial_expires_at" in row.keys() else None
    trial_expired = False
    if plan == "free" and settings.ENABLE_FREE_TRIAL and trial_exp:
        try:
            if datetime.fromisoformat(trial_exp) < now:
                trial_expired = True
        except ValueError:
            pass
    return {
        "id": row["id"],
        "identifier": row["identifier"],
        "full_name": row["full_name"],
        "status": row["status"],
        "plan": plan,
        "subscription_expires_at": exp,
        "trial_expires_at": trial_exp,
        "trial_expired": trial_expired,
        "credits_balance": row["credits_balance"],
        "created_at": row["created_at"],
        "approved_at": row["approved_at"],
    }


def get_current_user(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="يرجى تسجيل الدخول أولًا.")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="رمز الجلسة غير صالح.")
    token_hash = _hash_secret(token)
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT u.*, s.expires_at AS session_expires
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="انتهت الجلسة أو تم الدخول من جهاز آخر.")
        if datetime.fromisoformat(row["session_expires"]) < datetime.now(timezone.utc):
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
            raise HTTPException(status_code=401, detail="انتهت صلاحية الجلسة، أعد تسجيل الدخول.")
        return row


def require_admin(x_admin_key: Optional[str] = Header(default=None)):
    if not x_admin_key or not hmac.compare_digest(x_admin_key, settings.ADMIN_API_KEY):
        raise HTTPException(status_code=403, detail="مفتاح الإدارة غير صحيح.")
    return True


# ---------- Schemas ----------
class RegisterPasswordBody(BaseModel):
    identifier: str = Field(..., min_length=4, max_length=120)
    full_name: str = Field(default="", max_length=80)
    password: str = Field(..., min_length=6, max_length=100)
    confirm_password: str = Field(..., min_length=6, max_length=100)
    accepted_terms: bool = Field(default=False)
    device_name: str = Field(default="", max_length=80)


class LoginPasswordBody(BaseModel):
    identifier: str = Field(..., min_length=4, max_length=120)
    password: str = Field(..., min_length=6, max_length=100)
    device_name: str = Field(default="", max_length=80)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(..., min_length=6, max_length=100)
    new_password: str = Field(..., min_length=6, max_length=100)


class RequestOtpBody(BaseModel):
    identifier: str = Field(..., min_length=4, max_length=120)
    full_name: str = Field(default="", max_length=80)


class VerifyOtpBody(BaseModel):
    identifier: str = Field(..., min_length=4, max_length=120)
    code: str = Field(..., min_length=4, max_length=12)
    full_name: str = Field(default="", max_length=80)


class RedeemCodeBody(BaseModel):
    code: str = Field(..., min_length=3, max_length=64)


class VodafoneCashBody(BaseModel):
    amount_egp: int = Field(..., ge=1, le=50000)
    sender_phone: str = Field(..., min_length=8, max_length=25)
    reference_code: str = Field(..., min_length=3, max_length=64)
    plan_type: str = Field(default="monthly", pattern="^(monthly|bimonthly|quarterly|semiannual|annual)$")
    note: str = Field(default="", max_length=300)
    receipt_image_base64: str = Field(default="", max_length=2500000)


class AiChatBody(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    mode: str = Field(default="explain", pattern="^(explain|summarize|quiz|anki|solve_image)$")
    image_base64: str | None = Field(default=None, max_length=2_500_000)
    image_mime: str = Field(default="image/jpeg", max_length=64)


class LeaderboardSyncBody(BaseModel):
    stage: str = Field(default="secondary", pattern="^(primary|prep|secondary|university|postgrad)$")
    weekly_xp: int = Field(default=0, ge=0, le=100000)
    total_xp: int = Field(default=0, ge=0, le=1000000)
    opt_in: bool = True


class SupportTicketBody(BaseModel):
    subject: str = Field(..., min_length=3, max_length=120)
    message: str = Field(..., min_length=5, max_length=2000)


class AdminUserUpdateBody(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(pending_approval|approved|rejected|suspended)$")
    credits_delta: Optional[int] = Field(default=None, ge=-10000, le=100000)
    plan: Optional[str] = Field(default=None, pattern="^(free|pro)$")
    duration_days: Optional[int] = Field(default=None, ge=1, le=3650)


class AdminCreateCodeBody(BaseModel):
    code: Optional[str] = Field(default=None, max_length=40)
    plan: str = Field(default="pro", pattern="^(free|pro)$")
    duration_days: int = Field(default=30, ge=1, le=3650)
    bonus_credits: int = Field(default=250, ge=0, le=100000)
    max_uses: int = Field(default=1, ge=1, le=10000)


class AdminReviewPaymentBody(BaseModel):
    action: str = Field(..., pattern="^(approve|reject)$")
    admin_note: str = Field(default="", max_length=300)


class AdminReplyTicketBody(BaseModel):
    status: str = Field(default="resolved", pattern="^(open|in_progress|resolved)$")
    admin_reply: str = Field(..., min_length=2, max_length=2000)


# ---------- Landing / Download Page & Health ----------
@app.get("/", response_class=HTMLResponse)
@app.get("/download", response_class=HTMLResponse)
def download_page():
    html_path = Path(__file__).resolve().parent / "download.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "service": "Study Quest Backend",
        "version": "2.0.0",
        "ai_configured": bool(settings.AI_API_KEY),
        "ai_provider": settings.AI_PROVIDER,
        "require_admin_approval": settings.REQUIRE_ADMIN_APPROVAL,
        "require_access_gate": settings.REQUIRE_ACCESS_GATE,
        "owner_whatsapp_number": settings.OWNER_WHATSAPP_NUMBER,
        "apk_download_url": settings.APK_DOWNLOAD_URL,
        "dev_mode": settings.DEV_MODE,
    }


# ---------- Auth: Password + OTP ----------
@app.post("/api/auth/register")
async def register_with_password(body: RegisterPasswordBody, background_tasks: BackgroundTasks):
    if not body.accepted_terms:
        raise HTTPException(status_code=400, detail="يجب الموافقة على سياسة الخصوصية وشروط الاستخدام.")
    if body.password != body.confirm_password:
        raise HTTPException(status_code=400, detail="كلمتا المرور غير متطابقتين.")
    identifier = _normalize_identifier(body.identifier)
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()

    with db_session() as conn:
        existing = conn.execute("SELECT id FROM users WHERE identifier = ?", (identifier,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="هذا الرقم مسجل بالفعل، استخدم تسجيل الدخول.")
        initial_status = "pending_approval" if settings.REQUIRE_ADMIN_APPROVAL else "approved"
        approved_at = None if settings.REQUIRE_ADMIN_APPROVAL else now_iso
        trial_exp = (now + timedelta(days=settings.FREE_TRIAL_DAYS)).isoformat() if settings.ENABLE_FREE_TRIAL else None
        cur = conn.execute(
            """
            INSERT INTO users (identifier, full_name, password_hash, accepted_terms, status, plan, trial_expires_at, credits_balance, created_at, approved_at)
            VALUES (?, ?, ?, 1, ?, 'free', ?, ?, ?, ?)
            """,
            (
                identifier,
                body.full_name.strip(),
                _hash_password(body.password),
                initial_status,
                trial_exp,
                settings.DEFAULT_FREE_CREDITS,
                now_iso,
                approved_at,
            ),
        )
        user_id = cur.lastrowid
        if settings.DEFAULT_FREE_CREDITS > 0:
            conn.execute(
                "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, settings.DEFAULT_FREE_CREDITS, "رصيد ترحيبي عند التسجيل", settings.DEFAULT_FREE_CREDITS, now_iso),
            )
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        raw_token = _issue_session(conn, user_id, body.device_name)

    user_dict = _row_to_user_dict(user)
    if os.getenv("VERCEL"):
        await notify_admin_new_user(user_dict)
    else:
        background_tasks.add_task(notify_admin_new_user, user_dict)
    return {"ok": True, "token": raw_token, "user": user_dict}


@app.post("/api/auth/login")
def login_with_password(body: LoginPasswordBody):
    identifier = _normalize_identifier(body.identifier)
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE identifier = ?", (identifier,)).fetchone()
        if not user or not _verify_password(body.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="رقم الهاتف أو كلمة المرور غير صحيحة.")
        raw_token = _issue_session(conn, user["id"], body.device_name)
    return {"ok": True, "token": raw_token, "user": _row_to_user_dict(user)}


@app.post("/api/auth/change-password")
def change_password(body: ChangePasswordBody, user=Depends(get_current_user)):
    if user["password_hash"] and not _verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="كلمة المرور الحالية غير صحيحة.")
    with db_session() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (_hash_password(body.new_password), user["id"]),
        )
    return {"ok": True, "message": "تم تحديث كلمة المرور بنجاح."}


async def _deliver_otp(identifier: str, otp: str) -> None:
    mode = settings.OTP_DELIVERY_MODE
    if mode == "webhook" and settings.OTP_WEBHOOK_URL:
        headers = {"Content-Type": "application/json"}
        if settings.OTP_WEBHOOK_TOKEN:
            headers["Authorization"] = f"Bearer {settings.OTP_WEBHOOK_TOKEN}"
        async with httpx.AsyncClient(timeout=15.0) as client:
            await client.post(
                settings.OTP_WEBHOOK_URL,
                headers=headers,
                json={"identifier": identifier, "otp": otp, "app": "Study Quest"},
            )
    elif mode == "whatsapp" and settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID:
        await send_whatsapp_message(identifier, f"رمز التحقق الخاص بك في Study Quest هو: {otp} (صالح لمدة 10 دقائق)")
    else:
        print(f"[Study Quest OTP] {identifier} -> {otp}")


@app.post("/api/auth/request-otp")
async def request_otp(body: RequestOtpBody):
    identifier = _normalize_identifier(body.identifier)
    otp = f"{secrets.randbelow(900000) + 100000}"
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    with db_session() as conn:
        conn.execute(
            "UPDATE otp_codes SET consumed = 1 WHERE identifier = ? AND consumed = 0",
            (identifier,),
        )
        conn.execute(
            "INSERT INTO otp_codes (identifier, code_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (identifier, _hash_secret(f"{identifier}:{otp}"), expires_at, utc_now_iso()),
        )
    await _deliver_otp(identifier, otp)
    resp = {"ok": True, "message": "تم إرسال رمز التحقق بنجاح."}
    if settings.DEV_MODE:
        resp["dev_otp"] = otp
    return resp


@app.post("/api/auth/verify-otp")
async def verify_otp(body: VerifyOtpBody, background_tasks: BackgroundTasks):
    identifier = _normalize_identifier(body.identifier)
    code = body.code.strip()
    now = datetime.now(timezone.utc)
    expected_hash = _hash_secret(f"{identifier}:{code}")

    with db_session() as conn:
        otp_row = conn.execute(
            "SELECT * FROM otp_codes WHERE identifier = ? AND consumed = 0 ORDER BY id DESC LIMIT 1",
            (identifier,),
        ).fetchone()
        if not otp_row:
            raise HTTPException(status_code=400, detail="لا يوجد رمز تحقق نشط، اطلب رمزًا جديدًا.")
        if datetime.fromisoformat(otp_row["expires_at"]) < now:
            conn.execute("UPDATE otp_codes SET consumed = 1 WHERE id = ?", (otp_row["id"],))
            raise HTTPException(status_code=400, detail="انتهت صلاحية رمز التحقق.")
        if otp_row["attempts"] >= 5:
            conn.execute("UPDATE otp_codes SET consumed = 1 WHERE id = ?", (otp_row["id"],))
            raise HTTPException(status_code=429, detail="تجاوزت عدد المحاولات المسموح، اطلب رمزًا جديدًا.")
        if not hmac.compare_digest(otp_row["code_hash"], expected_hash):
            conn.execute("UPDATE otp_codes SET attempts = attempts + 1 WHERE id = ?", (otp_row["id"],))
            raise HTTPException(status_code=400, detail="رمز التحقق غير صحيح.")

        conn.execute("UPDATE otp_codes SET consumed = 1 WHERE id = ?", (otp_row["id"],))

        user = conn.execute("SELECT * FROM users WHERE identifier = ?", (identifier,)).fetchone()
        is_new_user = False
        if not user:
            is_new_user = True
            initial_status = "pending_approval" if settings.REQUIRE_ADMIN_APPROVAL else "approved"
            approved_at = None if settings.REQUIRE_ADMIN_APPROVAL else utc_now_iso()
            trial_exp = (now + timedelta(days=settings.FREE_TRIAL_DAYS)).isoformat() if settings.ENABLE_FREE_TRIAL else None
            cur = conn.execute(
                """
                INSERT INTO users (identifier, full_name, status, plan, trial_expires_at, credits_balance, created_at, approved_at)
                VALUES (?, ?, ?, 'free', ?, ?, ?, ?)
                """,
                (
                    identifier,
                    body.full_name.strip(),
                    initial_status,
                    trial_exp,
                    settings.DEFAULT_FREE_CREDITS,
                    utc_now_iso(),
                    approved_at,
                ),
            )
            user_id = cur.lastrowid
            if settings.DEFAULT_FREE_CREDITS > 0:
                conn.execute(
                    "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                    (user_id, settings.DEFAULT_FREE_CREDITS, "رصيد ترحيبي عند التسجيل", settings.DEFAULT_FREE_CREDITS, utc_now_iso()),
                )
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        elif body.full_name.strip() and not user["full_name"]:
            conn.execute("UPDATE users SET full_name = ? WHERE id = ?", (body.full_name.strip(), user["id"]))
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()

        raw_token = _issue_session(conn, user["id"])

    user_dict = _row_to_user_dict(user)
    if is_new_user or user_dict["status"] == "pending_approval":
        if os.getenv("VERCEL"):
            await notify_admin_new_user(user_dict)
        else:
            background_tasks.add_task(notify_admin_new_user, user_dict)
    return {"ok": True, "token": raw_token, "user": user_dict}


@app.get("/api/me")
def get_me(user=Depends(get_current_user)):
    return {"ok": True, "user": _row_to_user_dict(user)}


@app.delete("/api/me")
def delete_my_account(user=Depends(get_current_user)):
    with db_session() as conn:
        _write_audit(conn, f"user:{user['id']}", "delete_account", str(user["identifier"]))
        conn.execute("DELETE FROM users WHERE id = ?", (user["id"],))
    return {"ok": True, "message": "تم حذف حسابك وجميع بياناتك نهائيًا."}


# ---------- Subscription & Activation Codes ----------
@app.post("/api/subscription/redeem")
def redeem_code(body: RedeemCodeBody, user=Depends(get_current_user)):
    if user["status"] != "approved":
        raise HTTPException(status_code=403, detail="حسابك بانتظار موافقة الإدارة قبل تفعيل الأكواد.")
    code = body.code.strip().upper()
    with db_session() as conn:
        ac = conn.execute("SELECT * FROM activation_codes WHERE code = ? AND is_active = 1", (code,)).fetchone()
        if not ac:
            raise HTTPException(status_code=404, detail="كود التفعيل غير صالح أو معطل.")
        if ac["used_count"] >= ac["max_uses"]:
            raise HTTPException(status_code=400, detail="تم استنفاد الحد الأقصى لاستخدام هذا الكود.")

        now = datetime.now(timezone.utc)
        current_exp = user["subscription_expires_at"]
        base_dt = now
        if current_exp:
            try:
                parsed = datetime.fromisoformat(current_exp)
                if parsed > now:
                    base_dt = parsed
            except ValueError:
                pass
        new_exp = (base_dt + timedelta(days=ac["duration_days"])).isoformat()
        new_credits = user["credits_balance"] + ac["bonus_credits"]

        conn.execute("UPDATE activation_codes SET used_count = used_count + 1 WHERE code = ?", (code,))
        conn.execute(
            "UPDATE users SET plan = ?, subscription_expires_at = ?, credits_balance = ? WHERE id = ?",
            (ac["plan"], new_exp, new_credits, user["id"]),
        )
        if ac["bonus_credits"] > 0:
            conn.execute(
                "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                (user["id"], ac["bonus_credits"], f"تفعيل كود {code}", new_credits, utc_now_iso()),
            )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    return {"ok": True, "message": "تم تفعيل الكود بنجاح!", "user": _row_to_user_dict(updated)}
