```python
"""Study Quest 2.0 — All-in-One Backend (main.py)"""
ADMIN_HTML = '<!DOCTYPE html>\n<html lang="ar" dir="rtl">\n<head>\n  <meta charset="UTF-8" />\n  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n  <title>لوحة إدارة Study Quest</title>\n  <style>\n    * { box-sizing: border-box; font-family: system-ui, -apple-system, \'Segoe UI\', Tahoma, sans-serif; }\n    body { margin: 0; background: #061419; color: #e2e8f0; padding: 20px; }\n    .wrap { max-width: 1180px; margin: 0 auto; }\n    .card { background: #0f2129; border: 1px solid rgba(45, 212, 191, 0.22); border-radius: 16px; padding: 16px; margin-bottom: 16px; }\n    h1, h2 { margin: 0 0 12px; color: #5eead4; }\n    .row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }\n    input, select, button { padding: 9px 12px; border-radius: 10px; border: 1px solid #1e3a46; background: #071920; color: #f8fafc; font-size: 14px; }\n    button { cursor: pointer; background: #14b8a6; color: #042f2e; font-weight: 700; border: none; }\n    button.sec { background: #1e293b; color: #cbd5e1; border: 1px solid #334155; }\n    button.danger { background: #ef4444; color: #fff; }\n    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 16px; }\n    .kpi { background: #0b1c23; border: 1px solid rgba(45, 212, 191, 0.2); border-radius: 14px; padding: 14px; }\n    .kpi .v { font-size: 26px; font-weight: 800; color: #2dd4bf; }\n    table { width: 100%; border-collapse: collapse; font-size: 13px; }\n    th, td { padding: 9px 8px; border-bottom: 1px solid #17303b; text-align: right; }\n    th { color: #99f6e4; }\n    .badge { padding: 3px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }\n    .b-ok { background: rgba(16, 185, 129, 0.2); color: #6ee7b7; }\n    .b-wait { background: rgba(245, 158, 11, 0.2); color: #fcd34d; }\n    .b-bad { background: rgba(239, 68, 68, 0.2); color: #fca5a5; }\n  </style>\n</head>\n<body>\n  <div class="wrap">\n    <div class="card">\n      <h1>لوحة تحكم Study Quest</h1>\n      <div class="row">\n        <input id="adminKey" type="password" placeholder="أدخل ADMIN_API_KEY" style="min-width:260px" />\n        <button onclick="loadOverview()">تسجيل الدخول وتحديث البيانات</button>\n        <span id="statusMsg" style="font-size:13px;color:#94a3b8"></span>\n      </div>\n    </div>\n\n    <div class="kpis" id="kpis"></div>\n\n    <div class="card">\n      <h2>إنشاء كود تفعيل جديد</h2>\n      <div class="row">\n        <input id="codeCustom" placeholder="كود مخصص (اختياري)" />\n        <select id="codePlan"><option value="pro">Pro</option><option value="free">Free</option></select>\n        <input id="codeDays" type="number" value="30" min="1" style="width:110px" title="عدد الأيام" />\n        <input id="codeCredits" type="number" value="250" min="0" style="width:120px" title="النقاط الإضافية" />\n        <input id="codeMaxUses" type="number" value="1" min="1" style="width:100px" title="مرات الاستخدام" />\n        <button onclick="createCode()">إنشاء الكود</button>\n      </div>\n    </div>\n\n    <div class="card">\n      <h2>طلبات فودافون كاش</h2>\n      <div style="overflow-x:auto"><table id="paymentsTable"></table></div>\n    </div>\n\n    <div class="card">\n      <h2>المستخدمون والموافقات</h2>\n      <div style="overflow-x:auto"><table id="usersTable"></table></div>\n    </div>\n\n    <div class="card">\n      <h2>أكواد التفعيل</h2>\n      <div style="overflow-x:auto"><table id="codesTable"></table></div>\n    </div>\n\n    <div class="card">\n      <h2>سجل رسائل واتساب وتيليجرام</h2>\n      <div style="overflow-x:auto"><table id="botsTable"></table></div>\n    </div>\n  </div>\n\n  <script>\n    const keyInput = document.getElementById(\'adminKey\');\n    keyInput.value = localStorage.getItem(\'sq_admin_key\') || \'\';\n    const esc = s => String(s ?? \'\').replace(/[&<>"\']/g, c => ({\'&\':\'&amp;\',\'<\':\'&lt;\',\'>\':\'&gt;\',\'"\':\'&quot;\',"\'":\'&#39;\'}[c]));\n\n    async function api(path, method = \'GET\', body = null) {\n      const key = keyInput.value.trim();\n      localStorage.setItem(\'sq_admin_key\', key);\n      const res = await fetch(path, {\n        method,\n        headers: { \'Content-Type\': \'application/json\', \'X-Admin-Key\': key },\n        body: body ? JSON.stringify(body) : null\n      });\n      const data = await res.json();\n      if (!res.ok) throw new Error(data.detail || \'خطأ في الطلب\');\n      return data;\n    }\n\n    function statusBadge(st) {\n      if (st === \'approved\') return \'<span class="badge b-ok">مفعل</span>\';\n      if (st === \'pending\' || st === \'pending_approval\') return \'<span class="badge b-wait">قيد المراجعة</span>\';\n      return `<span class="badge b-bad">${esc(st)}</span>`;\n    }\n\n    async function loadOverview() {\n      const msg = document.getElementById(\'statusMsg\');\n      try {\n        msg.textContent = \'جارٍ التحميل...\';\n        const d = await api(\'/api/admin/overview\');\n        msg.textContent = \'تم التحديث بنجاح\';\n        const k = d.kpis;\n        document.getElementById(\'kpis\').innerHTML = `\n          <div class="kpi"><div>إجمالي المستخدمين</div><div class="v">${k.users_total}</div></div>\n          <div class="kpi"><div>حسابات بانتظار الموافقة</div><div class="v">${k.users_pending}</div></div>\n          <div class="kpi"><div>تحويلات فودافون كاش معلقة</div><div class="v">${k.payments_pending}</div></div>\n          <div class="kpi"><div>أكواد تفعيل متاحة</div><div class="v">${k.active_codes}</div></div>\n          <div class="kpi"><div>ردود المساعد الذكي</div><div class="v">${k.ai_count}</div></div>\n        `;\n\n        document.getElementById(\'paymentsTable\').innerHTML = `\n          <tr><th>#</th><th>المستخدم</th><th>المبلغ</th><th>الهاتف</th><th>رقم العملية</th><th>الحالة</th><th>إجراء</th></tr>\n          ${d.payments.map(p => `<tr>\n            <td>${p.id}</td><td>${esc(p.user_identifier)}</td><td>${p.amount_egp} ج.م</td>\n            <td>${esc(p.sender_phone)}</td><td>${esc(p.reference_code)}</td><td>${statusBadge(p.status)}</td>\n            <td>${p.status === \'pending\' ? `<button onclick="reviewPayment(${p.id},\'approve\')">تفعيل</button> <button class="danger" onclick="reviewPayment(${p.id},\'reject\')">رفض</button>` : esc(p.admin_note || \'-\')}</td>\n          </tr>`).join(\'\')}\n        `;\n\n        document.getElementById(\'usersTable\').innerHTML = `\n          <tr><th>#</th><th>المعرف</th><th>الاسم</th><th>الحالة</th><th>الخطة</th><th>النقاط</th><th>إجراءات</th></tr>\n          ${d.users.map(u => `<tr>\n            <td>${u.id}</td><td>${esc(u.identifier)}</td><td>${esc(u.full_name || \'-\')}</td>\n            <td>${statusBadge(u.status)}</td><td>${esc(u.plan)}</td><td>${u.credits_balance}</td>\n            <td class="row">\n              ${u.status !== \'approved\' ? `<button onclick="updateUser(${u.id}, {status:\'approved\'})">موافقة</button>` : `<button class="sec" onclick="updateUser(${u.id}, {status:\'suspended\'})">إيقاف</button>`}\n              <button class="sec" onclick="updateUser(${u.id}, {credits_delta: 50})">+50 نقطة</button>\n            </td>\n          </tr>`).join(\'\')}\n        `;\n\n        document.getElementById(\'codesTable\').innerHTML = `\n          <tr><th>الكود</th><th>الخطة</th><th>الأيام</th><th>النقاط</th><th>الاستخدام</th><th>إرسال</th></tr>\n          ${d.codes.map(c => `<tr>\n            <td><code>${esc(c.code)}</code></td><td>${esc(c.plan)}</td><td>${c.duration_days}</td>\n            <td>${c.bonus_credits}</td><td>${c.used_count} / ${c.max_uses}</td>\n            <td class="row">\n              <button class="sec" onclick="navigator.clipboard?.writeText(\'${esc(c.code)}\');alert(\'تم نسخ الكود: ${esc(c.code)}\')">نسخ</button>\n              <a href="https://wa.me/?text=${encodeURIComponent(\'كود تفعيل Study Quest الخاص بك: \' + c.code + \' (المدة: \' + c.duration_days + \' يوم)\')}" target="_blank" style="color:#6ee7b7;font-weight:700;text-decoration:none">واتساب</a>\n            </td>\n          </tr>`).join(\'\')}\n        `;\n\n        document.getElementById(\'botsTable\').innerHTML = `\n          <tr><th>المنصة</th><th>المرسل</th><th>الرسالة</th><th>الرد</th><th>الوقت</th></tr>\n          ${d.bot_logs.map(b => `<tr><td>${esc(b.platform)}</td><td>${esc(b.sender_id)}</td><td>${esc(b.message_text)}</td><td>${esc(b.reply_text)}</td><td>${esc(b.created_at)}</td></tr>`).join(\'\')}\n        `;\n      } catch (e) {\n        msg.textContent = e.message;\n      }\n    }\n\n    async function updateUser(id, payload) {\n      await api(`/api/admin/users/${id}`, \'PATCH\', payload);\n      await loadOverview();\n    }\n\n    async function reviewPayment(id, action) {\n      await api(`/api/admin/payments/${id}/review`, \'POST\', { action, admin_note: action === \'approve\' ? \'تمت المراجعة والتفعيل\' : \'تعذر التحقق من التحويل\' });\n      await loadOverview();\n    }\n\n    async function createCode() {\n      const payload = {\n        code: document.getElementById(\'codeCustom\').value.trim() || null,\n        plan: document.getElementById(\'codePlan\').value,\n        duration_days: Number(document.getElementById(\'codeDays\').value || 30),\n        bonus_credits: Number(document.getElementById(\'codeCredits\').value || 250),\n        max_uses: Number(document.getElementById(\'codeMaxUses\').value || 1)\n      };\n      const res = await api(\'/api/admin/codes\', \'POST\', payload);\n      alert(\'تم إنشاء الكود: \' + res.code);\n      document.getElementById(\'codeCustom\').value = \'\';\n      await loadOverview();\n    }\n  </script>\n</body>\n</html>\n'
DOWNLOAD_HTML = '<!DOCTYPE html>\n<html lang="ar" dir="rtl">\n<head>\n  <meta charset="UTF-8" />\n  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n  <title>Study Quest 2.0 — التنزيل الرسمي وسياسة الخصوصية</title>\n  <style>\n    * { box-sizing: border-box; font-family: system-ui, -apple-system, \'Segoe UI\', Tahoma, sans-serif; }\n    body { margin: 0; background: #061419; color: #e2e8f0; padding: 24px 16px; line-height: 1.7; }\n    .wrap { max-width: 860px; margin: 0 auto; }\n    .card { background: #0f2129; border: 1px solid rgba(45, 212, 191, 0.25); border-radius: 20px; padding: 22px; margin-bottom: 18px; }\n    h1, h2 { color: #5eead4; margin-top: 0; }\n    .btn { display: inline-block; padding: 12px 22px; border-radius: 12px; background: #14b8a6; color: #042f2e; font-weight: 800; text-decoration: none; margin-left: 8px; }\n    .btn-wa { background: #10b981; color: #022c22; }\n    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }\n    .box { background: #071920; border: 1px solid #17303b; border-radius: 14px; padding: 14px; }\n  </style>\n</head>\n<body>\n  <div class="wrap">\n    <div class="card">\n      <h1>📚 Study Quest 2.0 — التطبيق التعليمي المتكامل</h1>\n      <p>خطة مذاكرة ذكية، قفل محاضرات، حارس تركيز، المصحف الشريف كاملًا دون إنترنت، مواقيت الصلاة والمؤذن، ومحرك Study Quest AI.</p>\n      <p>\n        <a id="dlBtn" class="btn" href="#">⬇️ تنزيل تطبيق Android (APK)</a>\n        <a class="btn btn-wa" href="https://wa.me/201060953477" target="_blank">💬 تواصل عبر واتساب</a>\n      </p>\n      <p id="dlNote" style="font-size:13px;color:#94a3b8"></p>\n    </div>\n\n    <div class="card">\n      <h2>💳 الباقات المعتمدة</h2>\n      <div class="grid">\n        <div class="box"><strong>تجربة مجانية (Trial)</strong><br/>يومان مجانًا + 10 نقاط AI للتجربة</div>\n        <div class="box"><strong>الباقة الشهرية (30 يومًا)</strong><br/>49 جنيهًا مصريًا — 250 نقطة AI</div>\n        <div class="box"><strong>الباقة السنوية (365 يومًا)</strong><br/>349 جنيهًا مصريًا — 3000 نقطة AI</div>\n      </div>\n      <p style="font-size:13px;color:#cbd5e1;margin-top:12px">فودافون كاش المعتمد: <strong>01028027199</strong> • واتساب التفعيل: <strong>01060953477</strong></p>\n    </div>\n\n    <div class="card" id="privacy">\n      <h2>🔒 سياسة الخصوصية وشروط الاستخدام</h2>\n      <p><strong>1. جمع البيانات:</strong> يجمع التطبيق أقل قدر ضروري من البيانات (الاسم، رقم الهاتف، سجل الاشتراكات واستهلاك نقاط الذكاء الاصطناعي) لتشغيل الحساب وتأمينه.</p>\n      <p><strong>2. حماية كلمات المرور:</strong> تُحفظ كلمات المرور مشفرة بخوارزمية PBKDF2-SHA256 على الخادم ولا يتم تداولها كنص صريح أو إرسالها عبر واتساب.</p>\n      <p><strong>3. حذف الحساب:</strong> يحق للطالب حذف حسابه وجميع بياناته نهائيًا في أي وقت من داخل تبويب «الحساب والذكاء» في التطبيق.</p>\n      <p><strong>4. شروط الاستخدام:</strong> الحساب مخصص لجهاز واحد فقط في كل مرة، وتُفعل الاشتراكات من تاريخ التفعيل الفعلي بعد التحقق من الدفع أو الكود.</p>\n    </div>\n  </div>\n  <script>\n    fetch(\'/api/health\').then(r => r.json()).then(d => {\n      const btn = document.getElementById(\'dlBtn\');\n      const note = document.getElementById(\'dlNote\');\n      if (d.apk_download_url) {\n        btn.href = d.apk_download_url;\n      } else {\n        btn.style.opacity = \'0.6\';\n        note.textContent = \'سيظهر رابط التنزيل المباشر هنا فور ضبط APK_DOWNLOAD_URL في إعدادات الخادم.\';\n      }\n    }).catch(() => {});\n  </script>\n</body>\n</html>\n'

# === CONFIG ===
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:
    pass


def _as_bool(val: str, default: bool = False) -> bool:
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    DEV_MODE: bool = _as_bool(os.getenv("DEV_MODE"), True)
    PORT: int = int(os.getenv("PORT", "8000"))
    DATABASE_PATH: str = os.getenv(
        "DATABASE_PATH",
        str(Path(__file__).resolve().parent / "study_quest.db"),
    )
    CORS_ORIGINS: list[str] = [
        o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()
    ]

    ADMIN_API_KEY: str = os.getenv("ADMIN_API_KEY", "change-this-strong-admin-key-immediately")
    APP_SECRET: str = os.getenv("APP_SECRET", "change-this-app-secret-immediately")

    REQUIRE_ADMIN_APPROVAL: bool = _as_bool(os.getenv("REQUIRE_ADMIN_APPROVAL"), False)
    REQUIRE_ACCESS_GATE: bool = _as_bool(os.getenv("REQUIRE_ACCESS_GATE"), True)
    ENABLE_FREE_TRIAL: bool = _as_bool(os.getenv("ENABLE_FREE_TRIAL"), True)
    FREE_TRIAL_DAYS: int = int(os.getenv("FREE_TRIAL_DAYS", "2"))
    SINGLE_DEVICE_ONLY: bool = _as_bool(os.getenv("SINGLE_DEVICE_ONLY"), True)
    DEFAULT_FREE_CREDITS: int = int(os.getenv("DEFAULT_FREE_CREDITS", "10"))
    AI_COST_PER_MESSAGE: int = int(os.getenv("AI_COST_PER_MESSAGE", "1"))
    AI_DAILY_CREDIT_LIMIT: int = int(os.getenv("AI_DAILY_CREDIT_LIMIT", "30"))

    OWNER_WHATSAPP_NUMBER: str = os.getenv("OWNER_WHATSAPP_NUMBER", "201060953477").strip().lstrip("+")
    VODAFONE_CASH_NUMBER: str = os.getenv("VODAFONE_CASH_NUMBER", "01028027199")
    VODAFONE_CASH_INSTRUCTIONS: str = os.getenv(
        "VODAFONE_CASH_INSTRUCTIONS",
        "افتح واتساب (01060953477) للتواصل وتأكيد الدفع كاش أو حوّل على فودافون كاش (01028027199) ثم أرسل رقم العملية للمراجعة والتفعيل.",
    )
    PRO_MONTHLY_PRICE_EGP: int = int(os.getenv("PRO_MONTHLY_PRICE_EGP", "49"))
    PRO_MONTHLY_CREDITS: int = int(os.getenv("PRO_MONTHLY_CREDITS", "250"))
    PRO_ANNUAL_PRICE_EGP: int = int(os.getenv("PRO_ANNUAL_PRICE_EGP", "349"))
    PRO_ANNUAL_CREDITS: int = int(os.getenv("PRO_ANNUAL_CREDITS", "3000"))

    ADMIN_TELEGRAM_CHAT_ID: str = os.getenv("ADMIN_TELEGRAM_CHAT_ID", "").strip()
    ADMIN_NOTIFY_WEBHOOK_URL: str = os.getenv("ADMIN_NOTIFY_WEBHOOK_URL", "").strip()

    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "gemini").strip().lower()
    AI_API_KEY: str = os.getenv("AI_API_KEY", "").strip()
    AI_MODEL: str = os.getenv("AI_MODEL", "gemini-2.0-flash").strip()
    AI_BASE_URL: str = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")

    OTP_DELIVERY_MODE: str = os.getenv("OTP_DELIVERY_MODE", "console").strip().lower()
    OTP_WEBHOOK_URL: str = os.getenv("OTP_WEBHOOK_URL", "").strip()
    OTP_WEBHOOK_TOKEN: str = os.getenv("OTP_WEBHOOK_TOKEN", "").strip()

    WHATSAPP_VERIFY_TOKEN: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "study-quest-wa-verify").strip()
    WHATSAPP_ACCESS_TOKEN: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    WHATSAPP_PHONE_NUMBER_ID: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    WHATSAPP_APP_SECRET: str = os.getenv("WHATSAPP_APP_SECRET", "").strip()

    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    TELEGRAM_WEBHOOK_SECRET: str = os.getenv("TELEGRAM_WEBHOOK_SECRET", "study-quest-tg-secret").strip()
    APK_DOWNLOAD_URL: str = os.getenv("APK_DOWNLOAD_URL", "").strip()


settings = Settings()


# === DATABASE ===
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator



def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    db_path = Path(settings.DATABASE_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db_session() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                identifier TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL DEFAULT '',
                accepted_terms INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending_approval',
                plan TEXT NOT NULL DEFAULT 'free',
                subscription_expires_at TEXT,
                trial_expires_at TEXT,
                credits_balance INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                approved_at TEXT
            );

            CREATE TABLE IF NOT EXISTS otp_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                identifier TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                consumed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                device_name TEXT NOT NULL DEFAULT '',
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS activation_codes (
                code TEXT PRIMARY KEY,
                plan TEXT NOT NULL DEFAULT 'pro',
                duration_days INTEGER NOT NULL DEFAULT 30,
                bonus_credits INTEGER NOT NULL DEFAULT 250,
                max_uses INTEGER NOT NULL DEFAULT 1,
                used_count INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vodafone_cash_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_egp INTEGER NOT NULL,
                sender_phone TEXT NOT NULL,
                reference_code TEXT NOT NULL UNIQUE,
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                plan_granted TEXT NOT NULL DEFAULT 'pro',
                duration_days INTEGER NOT NULL DEFAULT 30,
                credits_granted INTEGER NOT NULL DEFAULT 250,
                admin_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS credit_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                delta INTEGER NOT NULL,
                reason TEXT NOT NULL,
                balance_after INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ai_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                model TEXT NOT NULL DEFAULT '',
                credits_used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS bot_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                sender_id TEXT NOT NULL,
                message_text TEXT NOT NULL,
                reply_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS support_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                admin_reply TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )


# === AI SERVICE ===
import httpx

SYSTEM_PROMPT = (
    "أنت المساعد الذكي داخل تطبيق Study Quest لمساعدة الطلاب في المذاكرة. "
    "أجب بالعربية الواضحة والمختصرة، واشرح المفاهيم خطوة بخطوة، واقترح أسئلة مراجعة عملية عند الحاجة."
)


class AIProviderError(Exception):
    pass


async def generate_study_reply(prompt: str, history: list[dict[str, str]] | None = None) -> tuple[str, str]:
    if not settings.AI_API_KEY:
        raise AIProviderError("مفتاح الذكاء الاصطناعي AI_API_KEY غير مضبوط في إعدادات الخادم (.env).")

    provider = settings.AI_PROVIDER
    model = settings.AI_MODEL
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        for item in history[-6:]:
            role = item.get("role", "user")
            if role in ("user", "assistant") and item.get("content"):
                messages.append({"role": role, "content": item["content"]})
    messages.append({"role": "user", "content": prompt})

    async with httpx.AsyncClient(timeout=45.0) as client:
        if provider == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={settings.AI_API_KEY}"
            )
            contents = []
            for m in messages:
                if m["role"] == "system":
                    continue
                contents.append({
                    "role": "model" if m["role"] == "assistant" else "user",
                    "parts": [{"text": m["content"]}],
                })
            payload = {
                "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.5, "maxOutputTokens": 1200},
            }
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                raise AIProviderError(f"خطأ من مزود Gemini ({resp.status_code}): {resp.text[:300]}")
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise AIProviderError("لم يرجع Gemini أي إجابة.")
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).strip()
            if not text:
                raise AIProviderError("الرد النصي من Gemini فارغ.")
            return text, model

        base_url = settings.AI_BASE_URL
        if provider == "groq":
            base_url = "https://api.groq.com/openai/v1"
        elif provider == "openai":
            base_url = "https://api.openai.com/v1"

        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.AI_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.5,
            "max_tokens": 1200,
        }
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise AIProviderError(f"خطأ من مزود الذكاء الاصطناعي ({resp.status_code}): {resp.text[:300]}")
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise AIProviderError("لم يرجع المزود أي إجابة.")
        text = (choices[0].get("message", {}).get("content") or "").strip()
        if not text:
            raise AIProviderError("الإجابة النصية فارغة.")
        return text, model


# === BOTS & NOTIFICATIONS ===
import hashlib
import hmac
from datetime import datetime, timedelta, timezone
import httpx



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
            f"• رقم فودافون كاش للتحويل: {settings.VODAFONE_CASH_NUMBER}\n\n"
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
        await client.post(url, json={"callback_query_id": callback_query_id, "text": text, "show_alert": True})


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
            "inline_keyboard": [[
                {"text": "✅ قبول المستخدم", "callback_data": f"approve_user:{user['id']}"},
                {"text": "❌ رفض", "callback_data": f"reject_user:{user['id']}"},
            ]]
        }
        await send_telegram_message(settings.ADMIN_TELEGRAM_CHAT_ID, msg, reply_markup=kb)
    if settings.ADMIN_NOTIFY_WEBHOOK_URL:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(settings.ADMIN_NOTIFY_WEBHOOK_URL, json={"event": "new_user", "user": user, "text": msg})
        except Exception:
            pass


async def notify_admin_new_payment(user_identifier: str, payment_id: int, amount_egp: int, sender_phone: str, ref: str) -> None:
    msg = (
        f"💰 طلب دفع كاش / فودافون كاش جديد\n"
        f"• رقم الطلب: #{payment_id}\n"
        f"• المستخدم: {user_identifier}\n"
        f"• المبلغ: {amount_egp} ج.م\n"
        f"• رقم المحفظة: {sender_phone}\n"
        f"• المرجع: {ref}"
    )
    print(f"[Admin Notify] {msg}")
    if settings.ADMIN_TELEGRAM_CHAT_ID and settings.TELEGRAM_BOT_TOKEN:
        kb = {
            "inline_keyboard": [[
                {"text": "✅ تفعيل الدفع والباقة", "callback_data": f"approve_pay:{payment_id}"},
                {"text": "❌ رفض الدفع", "callback_data": f"reject_pay:{payment_id}"},
            ]]
        }
        await send_telegram_message(settings.ADMIN_TELEGRAM_CHAT_ID, msg, reply_markup=kb)
    if settings.ADMIN_NOTIFY_WEBHOOK_URL:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(settings.ADMIN_NOTIFY_WEBHOOK_URL, json={"event": "new_payment", "payment_id": payment_id, "text": msg})
        except Exception:
            pass


def handle_admin_telegram_callback(chat_id: str, data: str) -> str:
    if settings.ADMIN_TELEGRAM_CHAT_ID and str(chat_id) != str(settings.ADMIN_TELEGRAM_CHAT_ID):
        return "غير مصرح لك بتنفيذ هذا الإجراء."
    if ":" not in data:
        return "أمر غير معروف."
    action, raw_id = data.split(":", 1)
    try:
        target_id = int(raw_id)
    except ValueError:
        return "معرف غير صالح."

    now_iso = utc_now_iso()
    with db_session() as conn:
        if action in ("approve_user", "reject_user"):
            new_status = "approved" if action == "approve_user" else "rejected"
            u = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
            if not u:
                return "المستخدم غير موجود."
            conn.execute(
                "UPDATE users SET status = ?, approved_at = ? WHERE id = ?",
                (new_status, now_iso if new_status == "approved" else u["approved_at"], target_id),
            )
            return f"✅ تم قبول المستخدم #{target_id}" if new_status == "approved" else f"❌ تم رفض المستخدم #{target_id}"

        if action in ("approve_pay", "reject_pay"):
            pay = conn.execute("SELECT * FROM vodafone_cash_payments WHERE id = ?", (target_id,)).fetchone()
            if not pay:
                return "طلب الدفع غير موجود."
            if pay["status"] != "pending":
                return "تمت مراجعة هذا الطلب مسبقًا."
            if action == "reject_pay":
                conn.execute(
                    "UPDATE vodafone_cash_payments SET status = 'rejected', admin_note = 'تم الرفض من تيليجرام', reviewed_at = ? WHERE id = ?",
                    (now_iso, target_id),
                )
                return f"❌ تم رفض الدفع #{target_id}"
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
            return f"✅ تم تفعيل الدفع #{target_id} للمستخدم #{user['id']}"
    return "أمر غير مدعوم."


def log_bot_interaction(platform: str, sender_id: str, message_text: str, reply_text: str) -> None:
    with db_session() as conn:
        conn.execute(
            "INSERT INTO bot_logs (platform, sender_id, message_text, reply_text, created_at) VALUES (?, ?, ?, ?, ?)",
            (platform, sender_id, message_text, reply_text, utc_now_iso()),
        )


# === FASTAPI APP ===
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field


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
    plan_type: str = Field(default="monthly", pattern="^(monthly|annual)$")
    note: str = Field(default="", max_length=300)


class AiChatBody(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    mode: str = Field(default="explain", pattern="^(explain|summarize|quiz|anki)$")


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
    return HTMLResponse(DOWNLOAD_HTML)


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
def register_with_password(body: RegisterPasswordBody, background_tasks: BackgroundTasks):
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
def verify_otp(body: VerifyOtpBody, background_tasks: BackgroundTasks):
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
def submit_vodafone_payment(body: VodafoneCashBody, background_tasks: BackgroundTasks, user=Depends(get_current_user)):
    ref = body.reference_code.strip().upper()
    duration_days = 365 if body.plan_type == "annual" else 30
    credits_granted = settings.PRO_ANNUAL_CREDITS if body.plan_type == "annual" else settings.PRO_MONTHLY_CREDITS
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
    background_tasks.add_task(
        notify_admin_new_payment,
        user["identifier"],
        payment_id,
        body.amount_egp,
        body.sender_phone.strip(),
        ref,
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


# ---------- Support Tickets ----------
@app.post("/api/support")
def create_support_ticket(body: SupportTicketBody, user=Depends(get_current_user)):
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO support_tickets (user_id, subject, message, status, created_at) VALUES (?, ?, ?, 'open', ?)",
            (user["id"], body.subject.strip(), body.message.strip(), utc_now_iso()),
        )
        tid = cur.lastrowid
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
        reply_text, model_used = await generate_study_reply(prompt, history)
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
        result_text = handle_admin_telegram_callback(str(chat_id), cq.get("data", ""))
        await answer_telegram_callback(cq_id, result_text)
        if chat_id:
            await send_telegram_message(chat_id, result_text)
        return {"ok": True, "callback": result_text}
    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return {"ok": True, "ignored": True}
    chat_id = (msg.get("chat") or {}).get("id")
    text = msg.get("text") or ""
    if chat_id and text:
        reply = await build_bot_reply(text)
        await send_telegram_message(chat_id, reply)
        log_bot_interaction("telegram", str(chat_id), text, reply)
    return {"ok": True}


# ---------- Admin Dashboard & API ----------
@app.get("/admin", response_class=HTMLResponse)
def admin_ui():
    return HTMLResponse(ADMIN_HTML)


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

```
