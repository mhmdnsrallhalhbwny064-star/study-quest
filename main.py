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
    with db_session() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS user_cloud_state (user_id INTEGER PRIMARY KEY, payload TEXT NOT NULL DEFAULT '{}', updated_at TEXT NOT NULL)"
        )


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
    reference_code: str = Field(default="", max_length=64)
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


# ---------- Vodafone Cash Payments ----------
@app.get("/api/payments/vodafone-cash/info")
def vodafone_info():
    return {
        "ok": True,
        "owner_whatsapp_number": settings.OWNER_WHATSAPP_NUMBER,
        "receiver_number": settings.VODAFONE_CASH_NUMBER,
        "instructions": settings.VODAFONE_CASH_INSTRUCTIONS,
        "pro_monthly_price_egp": settings.PRO_MONTHLY_PRICE_EGP,
        "pro_monthly_credits": settings.PRO_MONTHLY_CREDITS,
        "pro_annual_price_egp": settings.PRO_ANNUAL_PRICE_EGP,
        "pro_annual_credits": settings.PRO_ANNUAL_CREDITS,
    }


@app.post("/api/payments/vodafone-cash")
async def submit_vodafone_payment(body: VodafoneCashBody, background_tasks: BackgroundTasks, user=Depends(get_current_user)):
    ref = body.reference_code.strip().upper() or f"VF-{user['id']}-{secrets.token_hex(3).upper()}"
    plan_map = {
        "monthly": (30, settings.PRO_MONTHLY_CREDITS),
        "bimonthly": (60, 600),
        "quarterly": (90, 1000),
        "semiannual": (180, 2000),
        "annual": (365, max(4000, settings.PRO_ANNUAL_CREDITS)),
    }
    duration_days, credits_granted = plan_map.get(body.plan_type, (30, settings.PRO_MONTHLY_CREDITS))
    with db_session() as conn:
        exists = conn.execute("SELECT id FROM vodafone_cash_payments WHERE reference_code = ?", (ref,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="رقم العملية مسجل مسبقًا.")
        cur = conn.execute(
            """
            INSERT INTO vodafone_cash_payments
            (user_id, amount_egp, sender_phone, reference_code, note, status, plan_granted, duration_days, credits_granted, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', 'pro', ?, ?, ?)
            """,
            (
                user["id"],
                body.amount_egp,
                body.sender_phone.strip(),
                ref,
                body.note.strip(),
                duration_days,
                credits_granted,
                utc_now_iso(),
            ),
        )
        payment_id = cur.lastrowid
    plan_names = {
        "monthly": "الشهرية (30 يوم + 250 نقطة)",
        "bimonthly": "الشهرين (60 يوم + 600 نقطة)",
        "quarterly": "3 شهور (90 يوم + 1000 نقطة)",
        "semiannual": "الترم 6 شهور (180 يوم + 2000 نقطة)",
        "annual": "السنوية (365 يوم + 4000 نقطة)",
    }
    if os.getenv("VERCEL"):
        await notify_admin_new_payment(
            user["identifier"],
            payment_id,
            body.amount_egp,
            body.sender_phone.strip(),
            ref,
            user["full_name"] or "",
            plan_names.get(body.plan_type, body.plan_type),
            body.note.strip(),
            body.receipt_image_base64,
        )
    else:
        background_tasks.add_task(
            notify_admin_new_payment,
            user["identifier"],
            payment_id,
            body.amount_egp,
            body.sender_phone.strip(),
            ref,
            user["full_name"] or "",
            plan_names.get(body.plan_type, body.plan_type),
            body.note.strip(),
            body.receipt_image_base64,
        )
    return {
        "ok": True,
        "payment_id": payment_id,
        "status": "pending",
        "message": "تم تسجيل طلب الدفع عبر فودافون كاش وإشعار الإدارة للمراجعة والتفعيل.",
    }


@app.get("/api/payments/my")
def my_payments(user=Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM vodafone_cash_payments WHERE user_id = ? ORDER BY id DESC LIMIT 25",
            (user["id"],),
        ).fetchall()
    return {"ok": True, "payments": [dict(r) for r in rows]}



class AnnouncementBody(BaseModel):
    message: str = Field(default="", max_length=2000)


@app.get("/api/announcement")
def get_announcement():
    with db_session() as conn:
        row = conn.execute("SELECT value, updated_at FROM app_settings WHERE key = 'global_announcement'").fetchone()
    return {
        "ok": True,
        "message": row["value"] if row else "",
        "updated_at": row["updated_at"] if row else "",
    }


@app.post("/api/admin/announcement", dependencies=[Depends(require_admin)])
def set_announcement(body: AnnouncementBody):
    msg = body.message.strip()
    with db_session() as conn:
        if not msg:
            conn.execute("DELETE FROM app_settings WHERE key = 'global_announcement'")
        else:
            conn.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES ('global_announcement', ?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (msg, utc_now_iso()),
            )
    return {"ok": True, "message": msg}


# ---------- Support Tickets ----------
@app.post("/api/support")
async def create_support_ticket(body: SupportTicketBody, user=Depends(get_current_user)):
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO support_tickets (user_id, subject, message, status, created_at) VALUES (?, ?, ?, 'open', ?)",
            (user["id"], body.subject.strip(), body.message.strip(), utc_now_iso()),
        )
        tid = cur.lastrowid
    await notify_admin_new_ticket(tid, user["identifier"], body.subject.strip(), body.message.strip())
    return {"ok": True, "ticket_id": tid, "message": "تم إرسال رسالة الدعم للإدارة."}


@app.get("/api/support/my")
def my_support_tickets(user=Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM support_tickets WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (user["id"],),
        ).fetchall()
    return {"ok": True, "tickets": [dict(r) for r in rows]}


# ---------- AI Tutor + Credits Engine ----------
@app.post("/api/ai/chat")
async def ai_chat(body: AiChatBody, user=Depends(get_current_user)):
    if user["status"] != "approved":
        raise HTTPException(status_code=403, detail="حسابك بانتظار موافقة الإدارة لاستخدام المساعد الذكي.")
    cost = settings.AI_COST_PER_MESSAGE
    mode_prefix = {
        "explain": "",
        "summarize": "[مطلوب تلخيص منظم في نقاط واضحة]\n",
        "quiz": "[مطلوب إنشاء أسئلة اختيار من متعدد مع الإجابات والشرح]\n",
        "anki": "[مطلوب تحويل المحتوى إلى بطاقات مراجعة سؤال/جواب]\n",
    }.get(body.mode, "")
    prompt = f"{mode_prefix}{body.prompt.strip()}"
    today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    with db_session() as conn:
        used_today = conn.execute(
            "SELECT COALESCE(SUM(credits_used), 0) FROM ai_messages WHERE user_id = ? AND created_at LIKE ?",
            (user["id"], f"{today_prefix}%"),
        ).fetchone()[0]
        if used_today + cost > settings.AI_DAILY_CREDIT_LIMIT:
            raise HTTPException(status_code=429, detail="وصلت إلى الحد اليومي لاستخدام الذكاء الاصطناعي، حاول غدًا.")

        cur = conn.execute(
            "UPDATE users SET credits_balance = credits_balance - ? WHERE id = ? AND credits_balance >= ?",
            (cost, user["id"], cost),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=402, detail="رصيد النقاط (Credits) غير كافٍ. اشحن عبر فودافون كاش أو كود تفعيل.")
        new_bal = conn.execute("SELECT credits_balance FROM users WHERE id = ?", (user["id"],)).fetchone()["credits_balance"]
        history_rows = conn.execute(
            "SELECT role, content FROM ai_messages WHERE user_id = ? ORDER BY id DESC LIMIT 6",
            (user["id"],),
        ).fetchall()
        history = [{"role": r["role"], "content": r["content"]} for r in reversed(history_rows)]

    try:
        reply_text, model_used = await generate_study_reply(prompt, history, image_base64=body.image_base64, image_mime=body.image_mime)
    except AIProviderError as exc:
        with db_session() as conn:
            conn.execute("UPDATE users SET credits_balance = credits_balance + ? WHERE id = ?", (cost, user["id"]))
        raise HTTPException(status_code=503, detail=str(exc))

    with db_session() as conn:
        now_iso = utc_now_iso()
        conn.execute(
            "INSERT INTO ai_messages (user_id, role, content, model, credits_used, created_at) VALUES (?, 'user', ?, ?, 0, ?)",
            (user["id"], prompt, model_used, now_iso),
        )
        conn.execute(
            "INSERT INTO ai_messages (user_id, role, content, model, credits_used, created_at) VALUES (?, 'assistant', ?, ?, ?, ?)",
            (user["id"], reply_text, model_used, cost, now_iso),
        )
        conn.execute(
            "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
            (user["id"], -cost, f"استخدام Study Quest AI ({body.mode})", new_bal, now_iso),
        )

    return {"ok": True, "reply": reply_text, "model": model_used, "credits_used": cost, "credits_balance": new_bal}




# ---------- Weekly Stage Leaderboard ----------
@app.post("/api/leaderboard/sync")
def sync_leaderboard(body: LeaderboardSyncBody, user=Depends(get_current_user)):
    with db_session() as conn:
        conn.execute(
            """
            UPDATE users
            SET study_stage = ?, weekly_xp = ?, total_xp = ?, leaderboard_opt_in = ?
            WHERE id = ?
            """,
            (body.stage, body.weekly_xp, body.total_xp, 1 if body.opt_in else 0, user["id"]),
        )
    return {"ok": True}


@app.get("/api/leaderboard")
def get_leaderboard(stage: str = "secondary", user=Depends(get_current_user)):
    if stage not in ("primary", "prep", "secondary", "university", "postgrad"):
        stage = "secondary"
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT id, full_name, weekly_xp, total_xp, study_stage
            FROM users
            WHERE status = 'approved' AND leaderboard_opt_in = 1 AND study_stage = ?
            ORDER BY weekly_xp DESC, total_xp DESC, id ASC
            LIMIT 15
            """,
            (stage,),
        ).fetchall()
        me_row = conn.execute(
            "SELECT id, full_name, weekly_xp, total_xp, study_stage FROM users WHERE id = ?",
            (user["id"],),
        ).fetchone()
    entries = [
        {
            "rank": idx + 1,
            "name": (r["full_name"] or "طالب مجتهد").strip(),
            "weekly_xp": int(r["weekly_xp"] or 0),
            "total_xp": int(r["total_xp"] or 0),
            "is_me": r["id"] == user["id"],
        }
        for idx, r in enumerate(rows)
    ]
    return {
        "ok": True,
        "stage": stage,
        "entries": entries,
        "me": {
            "name": (me_row["full_name"] or "أنت").strip() if me_row else "أنت",
            "weekly_xp": int(me_row["weekly_xp"] or 0) if me_row else 0,
            "total_xp": int(me_row["total_xp"] or 0) if me_row else 0,
        },
    }




class ReferralRedeemBody(BaseModel):
    code: str = Field(..., min_length=4, max_length=32)


@app.get("/api/referral/me")
def get_my_referral(user=Depends(get_current_user)):
    code = (user["referral_code"] if "referral_code" in user.keys() else "") or f"SQ{int(user['id']) + 1000}"
    with db_session() as conn:
        if not (user["referral_code"] if "referral_code" in user.keys() else ""):
            conn.execute("UPDATE users SET referral_code = ? WHERE id = ?", (code, user["id"]))
        invited_count = conn.execute("SELECT COUNT(*) FROM users WHERE referred_by = ?", (code,)).fetchone()[0]
    return {"ok": True, "referral_code": code, "invited_count": int(invited_count)}


@app.post("/api/referral/redeem")
def redeem_referral(body: ReferralRedeemBody, user=Depends(get_current_user)):
    target_code = body.code.strip().upper()
    my_code = (user["referral_code"] if "referral_code" in user.keys() else "") or f"SQ{int(user['id']) + 1000}"
    if target_code == my_code:
        raise HTTPException(status_code=400, detail="لا يمكنك استخدام كود الدعوة الخاص بك.")
    if user["referred_by"] if "referred_by" in user.keys() else "":
        raise HTTPException(status_code=400, detail="تم تفعيل كود دعوة لهذا الحساب مسبقًا.")
    with db_session() as conn:
        inviter = conn.execute("SELECT id, credits_balance FROM users WHERE referral_code = ?", (target_code,)).fetchone()
        if not inviter:
            raise HTTPException(status_code=404, detail="كود الدعوة غير موجود.")
        conn.execute("UPDATE users SET referred_by = ?, credits_balance = credits_balance + 15 WHERE id = ?", (target_code, user["id"]))
        conn.execute("UPDATE users SET credits_balance = credits_balance + 15 WHERE id = ?", (inviter["id"],))
    return {"ok": True, "message": "تم تفعيل كود الدعوة وإضافة 15 نقطة مجانية لك ولصديقك!"}


# ---------- WhatsApp & Telegram Webhooks ----------
@app.get("/api/webhooks/whatsapp")
def whatsapp_verify(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
):
    if hub_mode == "subscribe" and hub_verify_token == settings.WHATSAPP_VERIFY_TOKEN:
        return PlainTextResponse(content=hub_challenge or "")
    raise HTTPException(status_code=403, detail="فشل التحقق من Webhook واتساب.")


@app.post("/api/webhooks/whatsapp")
async def whatsapp_incoming(request: Request, x_hub_signature_26: Optional[str] = Header(default=None)):
    raw_body = await request.body()
    if not verify_whatsapp_signature(raw_body, x_hub_signature_26):
        raise HTTPException(status_code=403, detail="توقيع Meta Webhook غير صالح.")
    payload = await request.json()
    processed = 0
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                sender = msg.get("from", "")
                text = (msg.get("text") or {}).get("body", "")
                if not sender or not text:
                    continue
                reply = await build_bot_reply(text)
                await send_whatsapp_message(sender, reply)
                log_bot_interaction("whatsapp", sender, text, reply)
                processed += 1
    return {"ok": True, "processed": processed}


@app.post("/api/webhooks/telegram")
async def telegram_incoming(request: Request, x_telegram_bot_api_secret_token: Optional[str] = Header(default=None)):
    if settings.TELEGRAM_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="رمز سري غير صالح لتيليجرام.")
    update = await request.json()
    cq = update.get("callback_query")
    if cq:
        cq_id = cq.get("id", "")
        chat_id = ((cq.get("message") or {}).get("chat") or {}).get("id", "")
        result_text, markup = handle_admin_telegram_callback_rich(str(chat_id), cq.get("data", ""))
        if result_text == "__EXPORT_USERS_CSV__":
            await answer_telegram_callback(cq_id, "جاري تجهيز ملف الطلاب...")
            if chat_id:
                await send_telegram_document(chat_id, "students_backup.csv", build_users_csv_bytes(), "📥 نسخة كاملة من جميع الطلاب المسجلين وبياناتهم")
            return {"ok": True, "callback": "exported_csv"}
        await answer_telegram_callback(cq_id, result_text[:180])
        if chat_id:
            await send_telegram_message(chat_id, result_text, reply_markup=markup)
        return {"ok": True, "callback": result_text}
    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return {"ok": True, "ignored": True}
    chat_id = (msg.get("chat") or {}).get("id")
    text = msg.get("text") or ""
    if chat_id and text:
        replied_txt = ((msg.get("reply_to_message") or {}).get("text")) or ""
        admin_res = handle_admin_telegram_reply_to_message(chat_id, replied_txt, text) if (replied_txt and not text.startswith("/")) else None
        if admin_res is None:
            admin_res = handle_admin_telegram_message(chat_id, text)
        if admin_res is not None:
            reply, markup = admin_res
            if reply == "__EXPORT_USERS_CSV__":
                await send_telegram_document(chat_id, "students_backup.csv", build_users_csv_bytes(), "📥 نسخة كاملة من جميع الطلاب المسجلين وبياناتهم")
            else:
                await send_telegram_message(chat_id, reply, reply_markup=markup)
        else:
            reply = await build_bot_reply(text)
            await send_telegram_message(chat_id, reply)
        log_bot_interaction("telegram", str(chat_id), text, reply)
    return {"ok": True}




@app.post("/api/webhooks/telegram-messages")
async def telegram_messages_incoming(request: Request, x_telegram_bot_api_secret_token: Optional[str] = Header(default=None)):
    if settings.TELEGRAM_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="رمز سري غير صالح لتيليجرام.")
    update = await request.json()
    cq = update.get("callback_query")
    if cq:
        cq_id = cq.get("id", "")
        chat_id = ((cq.get("message") or {}).get("chat") or {}).get("id", "")
        result_text, markup = handle_admin_telegram_callback_rich(str(chat_id), cq.get("data", ""))
        await answer_messages_callback(cq_id, result_text[:180])
        if chat_id and result_text != "__EXPORT_USERS_CSV__":
            await send_messages_bot_message(chat_id, result_text, reply_markup=markup)
        return {"ok": True}
    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return {"ok": True, "ignored": True}
    chat_id = (msg.get("chat") or {}).get("id")
    text = msg.get("text") or ""
    if chat_id and text:
        replied_txt = ((msg.get("reply_to_message") or {}).get("text")) or ""
        admin_res = handle_admin_telegram_reply_to_message(chat_id, replied_txt, text) if (replied_txt and not text.startswith("/")) else None
        if admin_res is None:
            admin_res = handle_admin_telegram_message(chat_id, text)
        if admin_res is not None:
            reply, markup = admin_res
            await send_messages_bot_message(chat_id, reply, reply_markup=markup)
        else:
            help_txt = "💬 أهلاً بك في بوت رسائل Study Quest — اختر من الأزرار التفاعلية:"
            await send_messages_bot_message(chat_id, help_txt, reply_markup=messages_bot_menu_markup())
    return {"ok": True}


# ---------- Admin Dashboard & API ----------
@app.get("/admin", response_class=HTMLResponse)
def admin_ui():
    html_path = Path(__file__).resolve().parent / "admin.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))



@app.get("/api/admin/export-db", dependencies=[Depends(require_admin)])
def admin_export_db():
    db_file = Path(settings.DATABASE_PATH)
    if not db_file.exists():
        raise HTTPException(status_code=404, detail="ملف قاعدة البيانات غير موجود.")
    return FileResponse(path=str(db_file), filename="study_quest_backup.db", media_type="application/octet-stream")


@app.get("/api/admin/overview", dependencies=[Depends(require_admin)])
def admin_overview():
    with db_session() as conn:
        users_total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        users_pending = conn.execute("SELECT COUNT(*) FROM users WHERE status = 'pending_approval'").fetchone()[0]
        payments_pending = conn.execute("SELECT COUNT(*) FROM vodafone_cash_payments WHERE status = 'pending'").fetchone()[0]
        active_codes = conn.execute("SELECT COUNT(*) FROM activation_codes WHERE is_active = 1 AND used_count < max_uses").fetchone()[0]
        ai_count = conn.execute("SELECT COUNT(*) FROM ai_messages WHERE role = 'assistant'").fetchone()[0]
        users = [dict(r) for r in conn.execute("SELECT id, identifier, full_name, status, plan, subscription_expires_at, trial_expires_at, credits_balance, created_at, approved_at FROM users ORDER BY id DESC LIMIT 100").fetchall()]
        payments = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.*, u.identifier AS user_identifier
                FROM vodafone_cash_payments p
                JOIN users u ON u.id = p.user_id
                ORDER BY p.id DESC LIMIT 100
                """
            ).fetchall()
        ]
        codes = [dict(r) for r in conn.execute("SELECT * FROM activation_codes ORDER BY created_at DESC LIMIT 100").fetchall()]
        bot_logs = [dict(r) for r in conn.execute("SELECT * FROM bot_logs ORDER BY id DESC LIMIT 50").fetchall()]
        tickets = [
            dict(r)
            for r in conn.execute(
                "SELECT t.*, u.identifier AS user_identifier FROM support_tickets t JOIN users u ON u.id = t.user_id ORDER BY t.id DESC LIMIT 50"
            ).fetchall()
        ]
    return {
        "ok": True,
        "kpis": {
            "users_total": users_total,
            "users_pending": users_pending,
            "payments_pending": payments_pending,
            "active_codes": active_codes,
            "ai_count": ai_count,
        },
        "users": users,
        "payments": payments,
        "codes": codes,
        "bot_logs": bot_logs,
        "tickets": tickets,
    }


@app.patch("/api/admin/users/{user_id}", dependencies=[Depends(require_admin)])
def admin_update_user(user_id: int, body: AdminUserUpdateBody):
    with db_session() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="المستخدم غير موجود.")
        status = body.status or user["status"]
        approved_at = user["approved_at"]
        if body.status == "approved" and not approved_at:
            approved_at = utc_now_iso()
        new_credits = max(0, user["credits_balance"] + (body.credits_delta or 0))
        plan = body.plan or user["plan"]
        exp = user["subscription_expires_at"]
        if body.duration_days:
            exp = (datetime.now(timezone.utc) + timedelta(days=body.duration_days)).isoformat()
        conn.execute(
            "UPDATE users SET status = ?, approved_at = ?, credits_balance = ?, plan = ?, subscription_expires_at = ? WHERE id = ?",
            (status, approved_at, new_credits, plan, exp, user_id),
        )
        if body.credits_delta:
            conn.execute(
                "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, body.credits_delta, "تعديل إداري للرصيد", new_credits, utc_now_iso()),
            )
        _write_audit(conn, "admin", "update_user", f"user:{user_id}", f"status={status}, plan={plan}")
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"ok": True, "user": _row_to_user_dict(updated)}


@app.post("/api/admin/codes", dependencies=[Depends(require_admin)])
def admin_create_code(body: AdminCreateCodeBody):
    code = (body.code or f"SQ-{secrets.token_hex(4).upper()}").strip().upper()
    with db_session() as conn:
        if conn.execute("SELECT code FROM activation_codes WHERE code = ?", (code,)).fetchone():
            raise HTTPException(status_code=409, detail="الكود موجود بالفعل.")
        conn.execute(
            "INSERT INTO activation_codes (code, plan, duration_days, bonus_credits, max_uses, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (code, body.plan, body.duration_days, body.bonus_credits, body.max_uses, utc_now_iso()),
        )
        _write_audit(conn, "admin", "create_code", code, f"days={body.duration_days}, credits={body.bonus_credits}")
    return {"ok": True, "code": code}


@app.post("/api/admin/payments/{payment_id}/review", dependencies=[Depends(require_admin)])
def admin_review_payment(payment_id: int, body: AdminReviewPaymentBody):
    with db_session() as conn:
        pay = conn.execute("SELECT * FROM vodafone_cash_payments WHERE id = ?", (payment_id,)).fetchone()
        if not pay:
            raise HTTPException(status_code=404, detail="طلب الدفع غير موجود.")
        if pay["status"] != "pending":
            raise HTTPException(status_code=400, detail="تمت مراجعة هذا الطلب مسبقًا.")

        now_iso = utc_now_iso()
        if body.action == "reject":
            conn.execute(
                "UPDATE vodafone_cash_payments SET status = 'rejected', admin_note = ?, reviewed_at = ? WHERE id = ?",
                (body.admin_note.strip(), now_iso, payment_id),
            )
            _write_audit(conn, "admin", "reject_payment", f"payment:{payment_id}", body.admin_note)
            return {"ok": True, "status": "rejected"}

        user = conn.execute("SELECT * FROM users WHERE id = ?", (pay["user_id"],)).fetchone()
        now = datetime.now(timezone.utc)
        base_dt = now
        if user["subscription_expires_at"]:
            try:
                parsed = datetime.fromisoformat(user["subscription_expires_at"])
                if parsed > now:
                    base_dt = parsed
            except ValueError:
                pass
        new_exp = (base_dt + timedelta(days=pay["duration_days"])).isoformat()
        new_credits = user["credits_balance"] + pay["credits_granted"]
        new_status = "approved" if user["status"] == "pending_approval" else user["status"]
        approved_at = user["approved_at"] or (now_iso if new_status == "approved" else None)

        conn.execute(
            "UPDATE users SET status = ?, approved_at = ?, plan = ?, subscription_expires_at = ?, credits_balance = ? WHERE id = ?",
            (new_status, approved_at, pay["plan_granted"], new_exp, new_credits, user["id"]),
        )
        conn.execute(
            "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
            (user["id"], pay["credits_granted"], f"موافقة فودافون كاش #{payment_id}", new_credits, now_iso),
        )
        conn.execute(
            "UPDATE vodafone_cash_payments SET status = 'approved', admin_note = ?, reviewed_at = ? WHERE id = ?",
            (body.admin_note.strip(), now_iso, payment_id),
        )
        _write_audit(conn, "admin", "approve_payment", f"payment:{payment_id}", f"user:{user['id']}")
    return {"ok": True, "status": "approved", "credits_balance": new_credits}


@app.post("/api/admin/tickets/{ticket_id}/reply", dependencies=[Depends(require_admin)])
def admin_reply_ticket(ticket_id: int, body: AdminReplyTicketBody):
    with db_session() as conn:
        t = conn.execute("SELECT id FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
        if not t:
            raise HTTPException(status_code=404, detail="التذكرة غير موجودة.")
        conn.execute(
            "UPDATE support_tickets SET status = ?, admin_reply = ?, updated_at = ? WHERE id = ?",
            (body.status, body.admin_reply.strip(), utc_now_iso(), ticket_id),
        )
        _write_audit(conn, "admin", "reply_ticket", f"ticket:{ticket_id}")
    return {"ok": True}


class ChannelFetchBody(BaseModel):
    url: str = Field(..., min_length=5, max_length=500)


@app.post("/api/channels/fetch")
async def fetch_public_channel_posts(body: ChannelFetchBody):
    import html as html_lib
    import httpx
    raw = body.url.strip()
    m = re.search(r"(?:https?://)?(?:t\.me|telegram\.me)/(?:s/)?([A-Za-z0-9_]{3,64})", raw, re.I)
    if not m:
        return {"ok": False, "items": [], "note": "هذا الرابط ليس قناة تليجرام عامة؛ يُلتقط تلقائياً عبر إشعارات الجهاز."}
    username = m.group(1)
    if username.startswith("+") or username.lower() == "joinchat":
        return {"ok": False, "items": [], "note": "هذه مجموعة/قناة خاصة؛ فعّل الالتقاط التلقائي للإشعارات لعرض رسائلها."}
    target = f"https://t.me/s/{username}"
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = await client.get(target)
        if resp.status_code >= 400:
            return {"ok": False, "items": [], "note": f"تعذر الوصول للقناة ({resp.status_code})."}
        page = resp.text
        blocks = re.findall(r'<div class="tgme_widget_message_wrap[^"]*"[^>]*>(.*?)<div class="tgme_widget_message_footer', page, re.S)
        items = []
        for blk in blocks[-15:]:
            post_m = re.search(r'data-post="([^"]+)"', blk)
            post_ref = post_m.group(1) if post_m else username
            post_url = f"https://t.me/{post_ref}"
            txt_m = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.S)
            raw_txt = txt_m.group(1) if txt_m else ""
            clean_txt = html_lib.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", raw_txt))).strip()
            clean_txt = re.sub(r"\s+", " ", clean_txt)[:400]
            has_vid = bool(re.search(r'tgme_widget_message_video|video_player', blk))
            has_doc = bool(re.search(r'tgme_widget_message_document', blk))
            kind = "video" if has_vid else ("file" if has_doc else "message")
            if not clean_txt and has_doc:
                clean_txt = "📄 ملف مرفق في القناة"
            elif not clean_txt and has_vid:
                clean_txt = "🎬 فيديو منشور في القناة"
            if clean_txt:
                items.append({"source": f"@{username}", "text": clean_txt, "url": post_url, "kind": kind})
        items.reverse()
        return {"ok": True, "channel": username, "items": items}
    except Exception as exc:
        return {"ok": False, "items": [], "note": f"تعذر جلب المنشورات حالياً: {str(exc)[:120]}"}


class CloudSyncBody(BaseModel):
    payload: str = Field(..., min_length=2, max_length=1500000)


@app.get("/api/cloud/sync")
def get_cloud_sync(user=Depends(get_current_user)):
    with db_session() as conn:
        row = conn.execute(
            "SELECT payload, updated_at FROM user_cloud_state WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
    if not row:
        return {"ok": True, "has_backup": False, "payload": None, "updated_at": None}
    return {"ok": True, "has_backup": True, "payload": row["payload"], "updated_at": row["updated_at"]}


@app.post("/api/cloud/sync")
def save_cloud_sync(body: CloudSyncBody, user=Depends(get_current_user)):
    now = utc_now_iso()
    with db_session() as conn:
        existing = conn.execute(
            "SELECT user_id FROM user_cloud_state WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE user_cloud_state SET payload = ?, updated_at = ? WHERE user_id = ?",
                (body.payload, now, user["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO user_cloud_state (user_id, payload, updated_at) VALUES (?, ?, ?)",
                (user["id"], body.payload, now),
            )
    return {"ok": True, "updated_at": now}
