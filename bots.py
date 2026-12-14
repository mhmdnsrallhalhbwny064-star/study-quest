import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
import httpx

from ai_service import AIProviderError, generate_study_reply
from config import settings
from database import db_session, utc_now_iso


def verify_whatsapp_signature(raw_body: bytes, signature_header: str | None) -> bool:
    if not settings.WHATSAPP_APP_SECRET:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        settings.WHATSAPP_APP_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def is_admin_telegram(chat_id: int | str) -> bool:
    allowed = {x for x in (settings.ADMIN_TELEGRAM_CHAT_ID, settings.MESSAGES_TELEGRAM_CHAT_ID) if x}
    return bool(allowed) and str(chat_id) in allowed


def messages_bot_menu_markup() -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "👥 قائمة الطلاب (اختر لمراسلة)", "callback_data": "msg_menu:students"},
            ],
            [
                {"text": "📩 تذاكر الدعم المفتوحة", "callback_data": "msg_menu:tickets"},
            ],
            [
                {"text": "📢 إعلان عام لكل الطلاب", "callback_data": "msg_menu:announce"},
                {"text": "🗑️ إيقاف الإعلان", "callback_data": "msg_menu:clear_announce"},
            ],
        ]
    }


def admin_main_menu_markup() -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "📊 إحصائيات السيرفر", "callback_data": "tg_menu:stats"},
                {"text": "⏳ طلبات التسجيل", "callback_data": "tg_menu:pending_users"},
            ],
            [
                {"text": "💳 طلبات الدفع", "callback_data": "tg_menu:pending_pays"},
                {"text": "🎟️ توليد كود تفعيل", "callback_data": "tg_menu:gen_code"},
            ],
            [
                {"text": "📩 تذاكر الدعم", "callback_data": "tg_menu:tickets"},
                {"text": "👥 آخر المستخدمين", "callback_data": "tg_menu:users"},
            ],
            [
                {"text": "📢 رسالة للطلاب", "callback_data": "tg_menu:announce_help"},
                {"text": "📥 تصدير كل الطلاب", "callback_data": "tg_menu:export_users"},
            ],
        ]
    }


def _build_stats_text() -> str:
    with db_session() as conn:
        total_u = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
        pending_u = conn.execute("SELECT COUNT(*) c FROM users WHERE status='pending'").fetchone()["c"]
        approved_u = conn.execute("SELECT COUNT(*) c FROM users WHERE status='approved'").fetchone()["c"]
        pro_u = conn.execute("SELECT COUNT(*) c FROM users WHERE plan IN ('pro','pro_annual')").fetchone()["c"]
        pending_p = conn.execute("SELECT COUNT(*) c FROM vodafone_cash_payments WHERE status='pending'").fetchone()["c"]
        approved_sum = conn.execute("SELECT COALESCE(SUM(amount_egp),0) s FROM vodafone_cash_payments WHERE status='approved'").fetchone()["s"]
        open_t = conn.execute("SELECT COUNT(*) c FROM support_tickets WHERE status='open'").fetchone()["c"]
    return (
        f"📊 إحصائيات Study Quest\n"
        f"• إجمالي الطلاب: {total_u} (مقبول: {approved_u} | معلق: {pending_u})\n"
        f"• المشتركون في Pro: {pro_u}\n"
        f"• طلبات دفع معلقة: {pending_p}\n"
        f"• إجمالي المدفوعات المعتمدة: {approved_sum} ج.م\n"
        f"• تذاكر دعم مفتوحة: {open_t}\n\n"
        f"💡 أوامر سريعة:\n"
        f"/approve <id> | /reject <id> | /ban <id>\n"
        f"/credits <id> <عدد_النقاط>\n"
        f"/plan <id> <أيام> [نقاط]\n"
        f"/code [أيام] [نقاط]\n"
        f"/user <id_أو_هاتف>\n"
        f"/reply <رقم_التذكرة> <الرد>"
    )


def _generate_code_in_db(days: int = 30, credits: int = 250, plan: str = "pro") -> str:
    code = f"SQ-{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
    with db_session() as conn:
        conn.execute(
            "INSERT INTO activation_codes (code, plan, duration_days, bonus_credits, max_uses, used_count, created_at) VALUES (?, ?, ?, ?, 1, 0, ?)",
            (code, plan, days, credits, utc_now_iso()),
        )
    return code


async def build_bot_reply(user_text: str) -> str:
    txt = (user_text or "").strip()
    if not txt:
        return "أهلاً بك في Study Quest! أرسل سؤالك الدراسي أو اكتب «دفع» لمعرفة تفاصيل الاشتراك."
    payment_keywords = ("دفع", "كاش", "فودافون", "سعر", "اشتراك", "باقة", "تفعيل", "كود", "شحن", "study quest")
    low = txt.lower()
    if any(k in low for k in payment_keywords):
        return (
            f"أهلاً بك في Study Quest 📚✨\n\n"
            f"💳 تفاصيل الاشتراك والدفع:\n"
            f"• الباقة الشهرية (30 يومًا): {settings.PRO_MONTHLY_PRICE_EGP} ج.م (تشمل {settings.PRO_MONTHLY_CREDITS} نقطة AI).\n"
            f"• الباقة السنوية (365 يومًا): {settings.PRO_ANNUAL_PRICE_EGP} ج.م (تشمل {settings.PRO_ANNUAL_CREDITS} نقطة AI).\n"
            f"• رقم التحويل (فودافون كاش / إنستا باي InstaPay): {settings.VODAFONE_CASH_NUMBER}\n\n"
            f"📌 خطوات التفعيل السريعة:\n"
            f"1) حوّل المبلغ على رقم فودافون كاش أعلاه (أو ادفع كاش حسب الاتفاق).\n"
            f"2) أرسل هنا صورة التحويل أو رقم العملية، أو سجّلها داخل التطبيق من شاشة الدفع.\n"
            f"3) سيتم مراجعة الدفع وتفعيل حسابك فورًا لتفتح معك كل المميزات تلقائيًا ✅"
        )
    if txt in ("/start", "/help", "مساعدة"):
        return (
            "أهلاً بك في بوت Study Quest 📚\n"
            "• اكتب «دفع» أو «سعر» لمعرفة تفاصيل الاشتراك وفودافون كاش.\n"
            "• أو أرسل أي سؤال دراسي وسأشرحه لك مباشرة."
        )
    if settings.AI_API_KEY:
        try:
            reply, _ = await generate_study_reply(txt)
            return reply
        except AIProviderError:
            pass
    return (
        f"تم استلام رسالتك في Study Quest: «{txt[:120]}».\n"
        "لتفعيل الردود الذكية التلقائية على البوت، تأكد من ضبط AI_API_KEY في إعدادات الخادم."
    )



def handle_admin_telegram_reply_to_message(chat_id: int | str, replied_text: str, reply_text: str) -> tuple[str, dict | None] | None:
    if not is_admin_telegram(chat_id) or not replied_text or not reply_text.strip():
        return None
    import re
    m_ticket = re.search(r"تذكرة\s+(?:ال)?دعم\s+(?:ال)?جديدة\s*#(\d+)", replied_text)
    if m_ticket:
        return handle_admin_telegram_message(chat_id, f"/reply {m_ticket.group(1)} {reply_text.strip()}")
    m_user = re.search(r"رقم الحساب:\s*#(\d+)", replied_text)
    if m_user:
        return handle_admin_telegram_message(chat_id, f"/msg {m_user.group(1)} {reply_text.strip()}")
    if "الإعلان العام" in replied_text:
        return handle_admin_telegram_message(chat_id, f"/announce {reply_text.strip()}")
    return None


def handle_admin_telegram_message(chat_id: int | str, text: str) -> tuple[str, dict | None] | None:
    """يعالج أوامر لوحة التحكم من تيليجرام للأدمن فقط. يرجع None إذا لم يكن أمر أدمن."""
    if not is_admin_telegram(chat_id):
        return None
    t = (text or "").strip()
    if not t:
        return None
    low = t.lower()

    if low in ("/admin", "/panel", "لوحة التحكم", "الادمن", "الأدمن"):
        return ("🎛️ لوحة تحكم Study Quest — اختر الإجراء:", admin_main_menu_markup())

    if low == "/stats":
        return (_build_stats_text(), admin_main_menu_markup())

    if low.startswith("/code"):
        parts = t.split()
        days = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 30
        credits = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 250
        code = _generate_code_in_db(days=days, credits=credits)
        return (f"🎟️ تم توليد كود تفعيل جديد:\n\n`{code}`\n\n• المدة: {days} يوم\n• الرصيد: {credits} نقطة AI", admin_main_menu_markup())

    if low.startswith("/approve ") or low.startswith("/reject ") or low.startswith("/ban "):
        cmd, raw_id = t.split(None, 1)
        if not raw_id.strip().isdigit():
            return ("⚠️ اكتب رقم الحساب الصحيح، مثال: /approve 3", None)
        uid = int(raw_id.strip())
        new_status = "approved" if cmd.lower() == "/approve" else ("suspended" if cmd.lower() == "/ban" else "rejected")
        with db_session() as conn:
            u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            if not u:
                return (f"❌ المستخدم #{uid} غير موجود.", None)
            conn.execute(
                "UPDATE users SET status = ?, approved_at = ? WHERE id = ?",
                (new_status, utc_now_iso() if new_status == "approved" else u["approved_at"], uid),
            )
        labels = {"approved": "✅ تم قبول", "rejected": "❌ تم رفض", "suspended": "⛔ تم إيقاف"}
        return (f"{labels[new_status]} الحساب #{uid} ({u['identifier']}).", None)

    if low.startswith("/credits "):
        parts = t.split()
        if len(parts) < 3 or not parts[1].isdigit():
            return ("⚠️ الصيغة: /credits <رقم_الحساب> <عدد_النقاط>\nمثال: /credits 2 100", None)
        uid = int(parts[1])
        try:
            delta = int(parts[2])
        except ValueError:
            return ("⚠️ عدد النقاط يجب أن يكون رقماً صحيحاً.", None)
        with db_session() as conn:
            u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            if not u:
                return (f"❌ المستخدم #{uid} غير موجود.", None)
            new_bal = max(0, int(u["credits_balance"] or 0) + delta)
            conn.execute("UPDATE users SET credits_balance = ? WHERE id = ?", (new_bal, uid))
            conn.execute(
                "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                (uid, delta, "تعديل يدوي من بوت تيليجرام", new_bal, utc_now_iso()),
            )
        return (f"⚡ تم تحديث رصيد الحساب #{uid} ({u['identifier']}) بمقدار {delta:+d} نقطة.\n• الرصيد الجديد: {new_bal} نقطة AI", None)

    if low.startswith("/plan "):
        parts = t.split()
        if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
            return ("⚠️ الصيغة: /plan <رقم_الحساب> <عدد_الأيام> [نقاط_إضافية]\nمثال: /plan 2 30 250", None)
        uid = int(parts[1])
        days = max(1, int(parts[2]))
        bonus = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
        with db_session() as conn:
            u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            if not u:
                return (f"❌ المستخدم #{uid} غير موجود.", None)
            now = datetime.now(timezone.utc)
            base_dt = now
            if u["subscription_expires_at"]:
                try:
                    parsed = datetime.fromisoformat(u["subscription_expires_at"])
                    if parsed > now:
                        base_dt = parsed
                except ValueError:
                    pass
            new_exp = (base_dt + timedelta(days=days)).isoformat()
            new_bal = int(u["credits_balance"] or 0) + bonus
            conn.execute(
                "UPDATE users SET status = 'approved', approved_at = COALESCE(approved_at, ?), plan = 'pro', subscription_expires_at = ?, credits_balance = ? WHERE id = ?",
                (utc_now_iso(), new_exp, new_bal, uid),
            )
            if bonus > 0:
                conn.execute(
                    "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                    (uid, bonus, f"تحديد اشتراك {days} يوم من تيليجرام", new_bal, utc_now_iso()),
                )
        return (f"✅ تم تفعيل اشتراك Pro للحساب #{uid} ({u['identifier']}) لمدة {days} يوم (+{bonus} نقطة AI).\n• الرصيد الحالي: {new_bal}", None)

    if low.startswith("/user "):
        q = t.split(None, 1)[1].strip()
        with db_session() as conn:
            if q.isdigit():
                u = conn.execute("SELECT * FROM users WHERE id = ?", (int(q),)).fetchone()
            else:
                u = conn.execute("SELECT * FROM users WHERE identifier LIKE ? ORDER BY id DESC LIMIT 1", (f"%{q}%",)).fetchone()
        if not u:
            return ("❌ لم يتم العثور على هذا المستخدم.", None)
        kb = {
            "inline_keyboard": [
                [
                    {"text": "✅ قبول", "callback_data": f"approve_user:{u['id']}"},
                    {"text": "❌ رفض", "callback_data": f"reject_user:{u['id']}"},
                ],
                [
                    {"text": "⏳ +30 يوم", "callback_data": f"add_days:{u['id']}:30"},
                    {"text": "⏳ +90 يوم", "callback_data": f"add_days:{u['id']}:90"},
                    {"text": "⏳ +365 يوم", "callback_data": f"add_days:{u['id']}:365"},
                ],
                [
                    {"text": "⚡ +100 نقطة AI", "callback_data": f"add_credits:{u['id']}:100"},
                ],
            ]
        }
        info = (
            f"👤 بيانات الطالب #{u['id']}\n"
            f"• الاسم: {u['full_name'] or 'غير مذكور'}\n"
            f"• الهاتف/المعرف: {u['identifier']}\n"
            f"• الحالة: {u['status']} | الباقة: {u['plan']}\n"
            f"• رصيد AI: {u['credits_balance']} نقطة\n"
            f"• المرحلة: {u['study_stage'] or 'secondary'}"
        )
        return (info, kb)

    if low.startswith("/announce "):
        msg_body = t.split(None, 1)[1].strip()
        if not msg_body:
            return ("⚠️ اكتب نص الرسالة بعد /announce", None)
        with db_session() as conn:
            conn.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES ('global_announcement', ?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (msg_body, utc_now_iso()),
            )
        return (f"📢 تم نشر الرسالة لكل الطلاب عند فتح التطبيق:\n\n{msg_body}\n\n(لإلغائها اكتب: /clear_announce)", admin_main_menu_markup())

    if low == "/clear_announce":
        with db_session() as conn:
            conn.execute("DELETE FROM app_settings WHERE key = 'global_announcement'")
        return ("✅ تم إيقاف رسالة الترحيب/الإعلان.", admin_main_menu_markup())

    if low == "/export":
        return ("__EXPORT_USERS_CSV__", None)

    if low.startswith("/msg "):
        parts = t.split(None, 2)
        if len(parts) < 3 or not parts[1].isdigit():
            return ("⚠️ الصيغة: /msg <رقم_الطالب> <نص_الرسالة>\nمثال: /msg 2 أهلاً بك، تم تفعيل حسابك!", None)
        uid = int(parts[1])
        body_txt = parts[2].strip()
        with db_session() as conn:
            u = conn.execute("SELECT id, identifier, full_name FROM users WHERE id = ?", (uid,)).fetchone()
            if not u:
                return (f"❌ الطالب #{uid} غير موجود.", None)
            conn.execute(
                "INSERT INTO support_tickets (user_id, subject, message, status, admin_reply, created_at, updated_at) VALUES (?, ?, ?, 'replied', ?, ?, ?)",
                (uid, "📩 رسالة خاصة من المصمم", "رسالة مباشرة لك من إدارة Study Quest", body_txt, utc_now_iso(), utc_now_iso()),
            )
        return (f"✅ تم إرسال رسالتك إلى الطالب #{uid} ({u['full_name'] or u['identifier']}) وستظهر له داخل التطبيق فوراً.", None)

    if low.startswith("/reply "):
        parts = t.split(None, 2)
        if len(parts) < 3 or not parts[1].isdigit():
            return ("⚠️ الصيغة: /reply <رقم_التذكرة> <نص_الرد>", None)
        tid = int(parts[1])
        reply_body = parts[2].strip()
        with db_session() as conn:
            tk = conn.execute("SELECT id FROM support_tickets WHERE id = ?", (tid,)).fetchone()
            if not tk:
                return (f"❌ التذكرة #{tid} غير موجودة.", None)
            conn.execute(
                "UPDATE support_tickets SET status = 'replied', admin_reply = ?, updated_at = ? WHERE id = ?",
                (reply_body, utc_now_iso(), tid),
            )
        return (f"✅ تم الرد على تذكرة الدعم #{tid} بنجاح.", None)

    return None


async def send_whatsapp_message(to_phone: str, text: str) -> bool:
    if not settings.WHATSAPP_ACCESS_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
        return False
    url = f"https://graph.facebook.com/v20.0/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": to_phone,
        "type": "text",
        "text": {"body": text[:4000]},
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        return resp.status_code < 400



def build_users_csv_bytes() -> bytes:
    import csv, io
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(["ID", "الاسم", "الهاتف/المعرف", "المرحلة", "الحالة", "الباقة", "انتهاء الاشتراك", "رصيد AI", "XP الأسبوعي", "إجمالي XP", "تاريخ التسجيل"])
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
        for r in rows:
            rk = r.keys()
            w.writerow([
                r["id"],
                r["full_name"] or "",
                r["identifier"],
                r["study_stage"] if "study_stage" in rk else "secondary",
                r["status"],
                r["plan"],
                r["subscription_expires_at"] or "",
                r["credits_balance"],
                r["weekly_xp"] if "weekly_xp" in rk else 0,
                r["total_xp"] if "total_xp" in rk else 0,
                r["created_at"],
            ])
    return buf.getvalue().encode("utf-8")


async def send_telegram_document(chat_id: int | str, filename: str, content: bytes, caption: str = "") -> bool:
    if not settings.TELEGRAM_BOT_TOKEN:
        return False
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendDocument"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            url,
            data={"chat_id": str(chat_id), "caption": caption[:900]},
            files={"document": (filename, content, "text/csv")},
        )
        return resp.status_code < 400



async def send_messages_bot_message(chat_id: int | str, text: str, reply_markup: dict | None = None) -> bool:
    tok = settings.MESSAGES_TELEGRAM_BOT_TOKEN or settings.TELEGRAM_BOT_TOKEN
    if not tok or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{tok}/sendMessage"
    payload: dict = {"chat_id": chat_id, "text": text[:4000]}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json=payload)
        return resp.status_code < 400


async def answer_messages_callback(callback_query_id: str, text: str) -> None:
    tok = settings.MESSAGES_TELEGRAM_BOT_TOKEN or settings.TELEGRAM_BOT_TOKEN
    if not tok:
        return
    url = f"https://api.telegram.org/bot{tok}/answerCallbackQuery"
    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(url, json={"callback_query_id": callback_query_id, "text": text[:190], "show_alert": True})


async def send_telegram_message(chat_id: int | str, text: str, reply_markup: dict | None = None) -> bool:
    if not settings.TELEGRAM_BOT_TOKEN:
        return False
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload: dict = {"chat_id": chat_id, "text": text[:4000]}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, json=payload)
        return resp.status_code < 400


async def answer_telegram_callback(callback_query_id: str, text: str) -> None:
    if not settings.TELEGRAM_BOT_TOKEN:
        return
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/answerCallbackQuery"
    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(url, json={"callback_query_id": callback_query_id, "text": text[:190], "show_alert": True})
async def notify_admin_new_user(user: dict) -> None:
    msg = (
        f"🚨 مستخدم جديد دخل Study Quest\n"
        f"• رقم الحساب: #{user['id']}\n"
        f"• الاسم: {user.get('full_name') or 'غير مذكور'}\n"
        f"• الهاتف/المعرف: {user['identifier']}\n"
        f"• الحالة: {user['status']}"
    )
    print(f"[Admin Notify] {msg}")
    if settings.ADMIN_TELEGRAM_CHAT_ID and settings.TELEGRAM_BOT_TOKEN:
        kb = {
            "inline_keyboard": [
                [
                    {"text": "✅ شهر (250ن)", "callback_data": f"approve_user_pkg:{user['id']}:30:250"},
                    {"text": "✅ شهرين (600ن)", "callback_data": f"approve_user_pkg:{user['id']}:60:600"},
                ],
                [
                    {"text": "✅ 3 شهور (1000ن)", "callback_data": f"approve_user_pkg:{user['id']}:90:1000"},
                    {"text": "✅ ترم (2000ن)", "callback_data": f"approve_user_pkg:{user['id']}:180:2000"},
                ],
                [
                    {"text": "✅ سنة (4000ن)", "callback_data": f"approve_user_pkg:{user['id']}:365:4000"},
                    {"text": "❌ رفض", "callback_data": f"reject_user:{user['id']}"},
                ],
            ]
        }
        await send_telegram_message(settings.ADMIN_TELEGRAM_CHAT_ID, msg, reply_markup=kb)
    msg_chat = settings.MESSAGES_TELEGRAM_CHAT_ID or settings.ADMIN_TELEGRAM_CHAT_ID
    if settings.MESSAGES_TELEGRAM_BOT_TOKEN and msg_chat:
        full_card = (
            f"👤 طالب جديد مسجل في Study Quest\n"
            f"• رقم الحساب: #{user['id']}\n"
            f"• الاسم: {user.get('full_name') or 'غير مذكور'}\n"
            f"• الهاتف/المعرف: {user['identifier']}\n"
            f"• الباقة: {user.get('plan', 'free')} | الرصيد: {user.get('credits_balance', 0)}⚡\n\n"
            f"💬 اعمل Reply على الرسالة دي واكتب كلامك وهيوصله جوا التطبيق فوراً!\n"
            f"أو اكتب: /msg {user['id']} رسالتك"
        )
        await send_messages_bot_message(msg_chat, full_card)
    if settings.ADMIN_NOTIFY_WEBHOOK_URL:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(settings.ADMIN_NOTIFY_WEBHOOK_URL, json={"event": "new_user", "user": user, "text": msg})
        except Exception:
            pass


async def send_telegram_photo(
    chat_id: str,
    photo_b64: str,
    caption: str,
    reply_markup: dict | None = None,
    bot_token: str = "",
) -> bool:
    token = (bot_token or settings.TELEGRAM_BOT_TOKEN).strip()
    if not token or not chat_id or not photo_b64:
        return False
    import base64
    raw_b64 = photo_b64.split(",", 1)[1] if "," in photo_b64 else photo_b64
    try:
        img_bytes = base64.b64decode(raw_b64)
    except Exception:
        return False
    if len(img_bytes) < 32:
        return False
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    data = {"chat_id": str(chat_id), "caption": caption[:1020]}
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(url, data=data, files={"photo": ("receipt.jpg", img_bytes, "image/jpeg")})
            return r.status_code == 200 and r.json().get("ok", False)
    except Exception:
        return False


async def notify_admin_new_payment(
    user_identifier: str,
    payment_id: int,
    amount_egp: int,
    sender_phone: str,
    ref: str,
    full_name: str = "",
    plan_label: str = "",
    note: str = "",
    receipt_image_base64: str = "",
) -> None:
    msg = (
        f"💰 طلب دفع جديد (فودافون كاش / إنستا باي)\n"
        f"• رقم الطلب: #{payment_id}\n"
        f"• الطالب: {full_name or 'غير مذكور'} ({user_identifier})\n"
        f"• الباقة المطلوبة: {plan_label or 'غير محددة'}\n"
        f"• المبلغ المُحوّل: {amount_egp} ج.م\n"
        f"• المحفظة المُحوّل منها: {sender_phone}\n"
        f"• صورة الإيصال: {'مرفقة ✅' if receipt_image_base64 else 'غير مرفقة'}"
        + (f"\n• ملاحظة الطالب: {note}" if note else "")
    )
    print(f"[Admin Notify] {msg}")
    if settings.ADMIN_TELEGRAM_CHAT_ID and settings.TELEGRAM_BOT_TOKEN:
        kb = {
            "inline_keyboard": [
                [
                    {"text": "✅ تفعيل الباقة المطلوبة", "callback_data": f"approve_pay:{payment_id}"},
                    {"text": "❌ رفض الدفع", "callback_data": f"reject_pay:{payment_id}"},
                ],
                [
                    {"text": "📅 شهر (250ن)", "callback_data": f"approve_pay_pkg:{payment_id}:30:250"},
                    {"text": "📘 شهرين (600ن)", "callback_data": f"approve_pay_pkg:{payment_id}:60:600"},
                    {"text": "🚀 3 شهور (1000ن)", "callback_data": f"approve_pay_pkg:{payment_id}:90:1000"},
                ],
                [
                    {"text": "🎓 ترم (2000ن)", "callback_data": f"approve_pay_pkg:{payment_id}:180:2000"},
                    {"text": "👑 سنة (4000ن)", "callback_data": f"approve_pay_pkg:{payment_id}:365:4000"},
                ],
            ]
        }
        sent_photo = False
        if receipt_image_base64:
            sent_photo = await send_telegram_photo(settings.ADMIN_TELEGRAM_CHAT_ID, receipt_image_base64, msg, reply_markup=kb)
        if not sent_photo:
            await send_telegram_message(settings.ADMIN_TELEGRAM_CHAT_ID, msg, reply_markup=kb)
    if settings.ADMIN_NOTIFY_WEBHOOK_URL:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(settings.ADMIN_NOTIFY_WEBHOOK_URL, json={"event": "new_payment", "payment_id": payment_id, "text": msg})
        except Exception:
            pass


async def notify_admin_new_ticket(ticket_id: int, user_identifier: str, subject: str, message: str) -> None:
    msg = (
        f"📩 تذكرة دعم جديدة #{ticket_id}\n"
        f"• الطالب: {user_identifier}\n"
        f"• الموضوع: {subject}\n"
        f"• الرسالة: {message[:500]}\n\n"
        f"💬 اعمل Reply على الرسالة دي للرد مباشرة جوا التطبيق، أو اكتب:\n/reply {ticket_id} ردك هنا"
    )
    msg_chat = settings.MESSAGES_TELEGRAM_CHAT_ID or settings.ADMIN_TELEGRAM_CHAT_ID
    if msg_chat and (settings.MESSAGES_TELEGRAM_BOT_TOKEN or settings.TELEGRAM_BOT_TOKEN):
        await send_messages_bot_message(msg_chat, msg)


def handle_admin_telegram_callback_rich(chat_id: str, data: str) -> tuple[str, dict | None]:
    if settings.ADMIN_TELEGRAM_CHAT_ID and str(chat_id) != str(settings.ADMIN_TELEGRAM_CHAT_ID):
        return ("غير مصرح لك بتنفيذ هذا الإجراء.", None)
    if ":" not in data:
        return ("أمر غير معروف.", None)
    action, raw_id = data.split(":", 1)

    if action == "msg_menu":
        if raw_id == "students":
            with db_session() as conn:
                rows = conn.execute("SELECT id, full_name, identifier FROM users ORDER BY id DESC LIMIT 10").fetchall()
            if not rows:
                return ("لا يوجد طلاب مسجلون بعد.", messages_bot_menu_markup())
            btns = [[{"text": f"💬 {(r['full_name'] or r['identifier'])} (#{r['id']})", "callback_data": f"msg_pick_user:{r['id']}"}] for r in rows]
            btns.append([{"text": "🔙 القائمة الرئيسية", "callback_data": "msg_menu:home"}])
            return ("👥 اختر الطالب الذي تريد مراسلته داخل التطبيق:", {"inline_keyboard": btns})
        if raw_id == "tickets":
            with db_session() as conn:
                rows = conn.execute("SELECT t.id, t.subject, u.identifier FROM support_tickets t JOIN users u ON u.id=t.user_id WHERE t.status='open' ORDER BY t.id DESC LIMIT 8").fetchall()
            if not rows:
                return ("✅ لا توجد تذاكر دعم مفتوحة حالياً.", messages_bot_menu_markup())
            btns = [[{"text": f"💬 رد على #{r['id']} ({r['identifier']})", "callback_data": f"msg_pick_ticket:{r['id']}"}] for r in rows]
            btns.append([{"text": "🔙 القائمة الرئيسية", "callback_data": "msg_menu:home"}])
            return ("📩 اختر التذكرة للرد عليها:", {"inline_keyboard": btns})
        if raw_id == "announce":
            return ("📢 اكتب نص الإعلان العام لجميع الطلاب في ردك على هذه الرسالة:", {"force_reply": True, "selective": True})
        if raw_id == "clear_announce":
            with db_session() as conn:
                conn.execute("DELETE FROM app_settings WHERE key = 'global_announcement'")
            return ("✅ تم إيقاف الإعلان العام.", messages_bot_menu_markup())
        return ("💬 اختر الإجراء المطلوب:", messages_bot_menu_markup())

    if action == "msg_pick_user" and raw_id.isdigit():
        return (f"✍️ اكتب رسالتك الآن للطالب رقم الحساب: #{raw_id} وستصله داخل التطبيق فوراً:", {"force_reply": True, "selective": True})

    if action == "msg_pick_ticket" and raw_id.isdigit():
        return (f"✍️ اكتب ردك الآن على تذكرة دعم جديدة #{raw_id}:", {"force_reply": True, "selective": True})

    if action == "tg_menu":
        if raw_id == "stats":
            return (_build_stats_text(), admin_main_menu_markup())
        if raw_id == "gen_code":
            code = _generate_code_in_db(days=30, credits=250)
            return (f"🎟️ تم توليد كود تفعيل (30 يوم + 250 نقطة AI):\n\n`{code}`", admin_main_menu_markup())
        if raw_id == "pending_users":
            with db_session() as conn:
                rows = conn.execute("SELECT id, full_name, identifier FROM users WHERE status='pending' ORDER BY id DESC LIMIT 8").fetchall()
            if not rows:
                return ("✅ لا توجد طلبات تسجيل معلقة حالياً.", admin_main_menu_markup())
            lines = ["⏳ طلبات التسجيل المعلقة:"]
            btns = []
            for r in rows:
                lines.append(f"• #{r['id']} | {r['full_name'] or 'بدون اسم'} | {r['identifier']}")
                btns.append([
                    {"text": f"✅ قبول #{r['id']}", "callback_data": f"approve_user:{r['id']}"},
                    {"text": f"❌ رفض #{r['id']}", "callback_data": f"reject_user:{r['id']}"},
                ])
            return ("\n".join(lines), {"inline_keyboard": btns})
        if raw_id == "pending_pays":
            with db_session() as conn:
                rows = conn.execute(
                    "SELECT p.id, p.amount_egp, p.sender_phone, u.identifier FROM vodafone_cash_payments p JOIN users u ON u.id=p.user_id WHERE p.status='pending' ORDER BY p.id DESC LIMIT 8"
                ).fetchall()
            if not rows:
                return ("✅ لا توجد طلبات دفع معلقة حالياً.", admin_main_menu_markup())
            lines = ["💳 طلبات الدفع المعلقة:"]
            btns = []
            for r in rows:
                lines.append(f"• #{r['id']} | {r['identifier']} | {r['amount_egp']} ج.م | محفظة: {r['sender_phone']}")
                btns.append([
                    {"text": f"✅ تفعيل #{r['id']}", "callback_data": f"approve_pay:{r['id']}"},
                    {"text": f"❌ رفض #{r['id']}", "callback_data": f"reject_pay:{r['id']}"},
                ])
            return ("\n".join(lines), {"inline_keyboard": btns})
        if raw_id == "tickets":
            with db_session() as conn:
                rows = conn.execute(
                    "SELECT t.id, t.subject, t.message, u.identifier FROM support_tickets t JOIN users u ON u.id=t.user_id WHERE t.status='open' ORDER BY t.id DESC LIMIT 8"
                ).fetchall()
            if not rows:
                return ("✅ لا توجد تذاكر دعم مفتوحة حالياً.", admin_main_menu_markup())
            lines = ["📩 تذاكر الدعم المفتوحة (للرد اكتب /reply <رقم> <رسالتك>):"]
            for r in rows:
                lines.append(f"• #{r['id']} ({r['identifier']}): {r['subject']} — {r['message'][:80]}")
            return ("\n".join(lines), admin_main_menu_markup())
        if raw_id == "users":
            with db_session() as conn:
                rows = conn.execute("SELECT id, full_name, identifier, status, plan, credits_balance FROM users ORDER BY id DESC LIMIT 10").fetchall()
            if not rows:
                return ("لا يوجد مستخدمون مسجلون بعد.", admin_main_menu_markup())
            lines = ["👥 آخر 10 مستخدمين:"]
            for r in rows:
                lines.append(f"• #{r['id']} | {r['full_name'] or '-'} | {r['identifier']} | {r['status']} | {r['plan']} | {r['credits_balance']}⚡")
            return ("\n".join(lines), admin_main_menu_markup())
        if raw_id == "announce_help":
            with db_session() as conn:
                cur = conn.execute("SELECT value FROM app_settings WHERE key='global_announcement'").fetchone()
            cur_txt = cur["value"] if cur else "لا توجد رسالة نشطة حالياً."
            return (
                f"📢 رسالة الترحيب/الإعلان داخل التطبيق:\n\nالحالية: {cur_txt}\n\n"
                f"• لنشر رسالة تظهر لكل طالب عند فتح التطبيق اكتب:\n/announce رسالتك هنا\n"
                f"• لإخفائها اكتب:\n/clear_announce",
                admin_main_menu_markup(),
            )
        if raw_id == "export_users":
            return ("__EXPORT_USERS_CSV__", admin_main_menu_markup())
        return ("قائمة غير معروفة.", admin_main_menu_markup())

    if action == "approve_user_pkg" and ":" in raw_id:
        parts = raw_id.split(":")
        if len(parts) == 3 and all(x.isdigit() for x in parts):
            uid, days, credits = int(parts[0]), int(parts[1]), int(parts[2])
            now_iso = utc_now_iso()
            with db_session() as conn:
                u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
                if not u:
                    return ("المستخدم غير موجود.", None)
                now = datetime.now(timezone.utc)
                base_dt = now
                if u["subscription_expires_at"]:
                    try:
                        parsed = datetime.fromisoformat(u["subscription_expires_at"])
                        if parsed > now:
                            base_dt = parsed
                    except ValueError:
                        pass
                new_exp = (base_dt + timedelta(days=days)).isoformat()
                nb = int(u["credits_balance"] or 0) + credits
                conn.execute(
                    "UPDATE users SET status='approved', approved_at=COALESCE(approved_at, ?), plan='pro', subscription_expires_at=?, credits_balance=? WHERE id=?",
                    (now_iso, new_exp, nb, uid),
                )
                conn.execute(
                    "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                    (uid, credits, f"تفعيل باقة ({days} يوم) من تيليجرام", nb, now_iso),
                )
            return (f"✅ تم قبول المستخدم #{uid} وتفعيل {days} يوم + {credits} نقطة AI (الرصيد: {nb})", None)

    if action == "approve_pay_pkg" and ":" in raw_id:
        parts = raw_id.split(":")
        if len(parts) == 3 and all(x.isdigit() for x in parts):
            pid, days, credits = int(parts[0]), int(parts[1]), int(parts[2])
            now_iso = utc_now_iso()
            with db_session() as conn:
                pay = conn.execute("SELECT * FROM vodafone_cash_payments WHERE id = ?", (pid,)).fetchone()
                if not pay:
                    return ("طلب الدفع غير موجود.", None)
                if pay["status"] != "pending":
                    return (f"طلب الدفع #{pid} تمت مراجعته مسبقًا.", None)
                u = conn.execute("SELECT * FROM users WHERE id = ?", (pay["user_id"],)).fetchone()
                now = datetime.now(timezone.utc)
                base_dt = now
                if u["subscription_expires_at"]:
                    try:
                        parsed = datetime.fromisoformat(u["subscription_expires_at"])
                        if parsed > now:
                            base_dt = parsed
                    except ValueError:
                        pass
                new_exp = (base_dt + timedelta(days=days)).isoformat()
                nb = int(u["credits_balance"] or 0) + credits
                conn.execute(
                    "UPDATE users SET status='approved', approved_at=COALESCE(approved_at, ?), plan='pro', subscription_expires_at=?, credits_balance=? WHERE id=?",
                    (now_iso, new_exp, nb, u["id"]),
                )
                conn.execute(
                    "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                    (u["id"], credits, f"تفعيل دفع #{pid} ({days} يوم)", nb, now_iso),
                )
                conn.execute(
                    "UPDATE vodafone_cash_payments SET status='approved', duration_days=?, credits_granted=?, reviewed_at=? WHERE id=?",
                    (days, credits, now_iso, pid),
                )
            return (f"✅ تم تفعيل الدفع #{pid} ومنح {days} يوم + {credits} نقطة AI للمستخدم #{u['id']} (الرصيد: {nb})", None)

    if action == "add_days" and ":" in raw_id:
        uid_s, days_s = raw_id.split(":", 1)
        if uid_s.isdigit() and days_s.isdigit():
            uid, days = int(uid_s), int(days_s)
            with db_session() as conn:
                u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
                if not u:
                    return ("المستخدم غير موجود.", None)
                now = datetime.now(timezone.utc)
                base_dt = now
                if u["subscription_expires_at"]:
                    try:
                        parsed = datetime.fromisoformat(u["subscription_expires_at"])
                        if parsed > now:
                            base_dt = parsed
                    except ValueError:
                        pass
                new_exp = (base_dt + timedelta(days=days)).isoformat()
                conn.execute("UPDATE users SET status='approved', approved_at=COALESCE(approved_at, ?), plan='pro', subscription_expires_at=? WHERE id=?", (utc_now_iso(), new_exp, uid))
            return (f"✅ تم إضافة {days} يوم اشتراك Pro للمستخدم #{uid}", None)

    if action == "add_credits" and ":" in raw_id:
        uid_s, cr_s = raw_id.split(":", 1)
        if uid_s.isdigit() and cr_s.isdigit():
            uid, cr = int(uid_s), int(cr_s)
            with db_session() as conn:
                u = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
                if not u:
                    return ("المستخدم غير موجود.", None)
                nb = int(u["credits_balance"] or 0) + cr
                conn.execute("UPDATE users SET credits_balance=? WHERE id=?", (nb, uid))
                conn.execute("INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)", (uid, cr, "إضافة من تيليجرام", nb, utc_now_iso()))
            return (f"⚡ تم إضافة {cr} نقطة AI للمستخدم #{uid} (الرصيد: {nb})", None)

    try:
        target_id = int(raw_id)
    except ValueError:
        return ("معرف غير صالح.", None)

    now_iso = utc_now_iso()
    with db_session() as conn:
        if action in ("approve_user", "reject_user"):
            new_status = "approved" if action == "approve_user" else "rejected"
            u = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
            if not u:
                return ("المستخدم غير موجود.", None)
            conn.execute(
                "UPDATE users SET status = ?, approved_at = ? WHERE id = ?",
                (new_status, now_iso if new_status == "approved" else u["approved_at"], target_id),
            )
            return (f"✅ تم قبول المستخدم #{target_id}" if new_status == "approved" else f"❌ تم رفض المستخدم #{target_id}", None)

        if action in ("approve_pay", "reject_pay"):
            pay = conn.execute("SELECT * FROM vodafone_cash_payments WHERE id = ?", (target_id,)).fetchone()
            if not pay:
                return ("طلب الدفع غير موجود.", None)
            if pay["status"] != "pending":
                return ("تمت مراجعة هذا الطلب مسبقًا.", None)
            if action == "reject_pay":
                conn.execute(
                    "UPDATE vodafone_cash_payments SET status = 'rejected', admin_note = 'تم الرفض من تيليجرام', reviewed_at = ? WHERE id = ?",
                    (now_iso, target_id),
                )
                return (f"❌ تم رفض الدفع #{target_id}", None)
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
            conn.execute(
                "UPDATE users SET status = 'approved', approved_at = COALESCE(approved_at, ?), plan = ?, subscription_expires_at = ?, credits_balance = ? WHERE id = ?",
                (now_iso, pay["plan_granted"], new_exp, new_credits, user["id"]),
            )
            conn.execute(
                "INSERT INTO credit_transactions (user_id, delta, reason, balance_after, created_at) VALUES (?, ?, ?, ?, ?)",
                (user["id"], pay["credits_granted"], f"تفعيل فودافون كاش #{target_id} (تيليجرام)", new_credits, now_iso),
            )
            conn.execute(
                "UPDATE vodafone_cash_payments SET status = 'approved', admin_note = 'تم التفعيل من تيليجرام', reviewed_at = ? WHERE id = ?",
                (now_iso, target_id),
            )
            return (f"✅ تم تفعيل الدفع #{target_id} للمستخدم #{user['id']}", None)
    return ("أمر غير مدعوم.", None)


def handle_admin_telegram_callback(chat_id: str, data: str) -> str:
    txt, _ = handle_admin_telegram_callback_rich(chat_id, data)
    return txt


def log_bot_interaction(platform: str, sender_id: str, message_text: str, reply_text: str) -> None:
    with db_session() as conn:
        conn.execute(
            "INSERT INTO bot_logs (platform, sender_id, message_text, reply_text, created_at) VALUES (?, ?, ?, ?, ?)",
            (platform, sender_id, message_text, reply_text, utc_now_iso()),
        )
