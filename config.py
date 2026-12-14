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
    DATABASE_URL: str = os.getenv("DATABASE_URL", "").strip()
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
    AI_MODEL: str = os.getenv("AI_MODEL", "gemini-3.8-flash").strip()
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
    MESSAGES_TELEGRAM_BOT_TOKEN: str = os.getenv("MESSAGES_TELEGRAM_BOT_TOKEN", "").strip()
    MESSAGES_TELEGRAM_CHAT_ID: str = os.getenv("MESSAGES_TELEGRAM_CHAT_ID", "").strip()
    APK_DOWNLOAD_URL: str = os.getenv("APK_DOWNLOAD_URL", "").strip()


settings = Settings()
