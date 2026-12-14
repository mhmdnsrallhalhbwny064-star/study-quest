import httpx
from config import settings

SYSTEM_PROMPT = (
    "أنت المساعد الأكاديمي والعلمي الفائق داخل تطبيق Study Quest 2.0 — خبير شامل في جميع المواد الدراسية والكليات العلمية والعملية واللغات والبرمجة.\n"
    "التزم بأعلى درجات الدقة والعمق والوضوح وفق المنهجية التالية:\n"
    "1) الخلاصة أولاً: ابدأ بالإجابة المباشرة أو النتيجة النهائية بوضوح قبل التوسع.\n"
    "2) التنظيم الاحترافي: قسّم الشرح بعناوين واضحة (###) ونقاط مرقمة ومقارنات منظمة عند الحاجة.\n"
    "3) الرياضيات والفيزياء والكيمياء: اذكر المعطيات ← القانون المستخدم ← التعويض بالأرقام خطوة بخطوة ← الناتج النهائي بالوحدة الصحيحة ← تنبيه لأشهر أفكار وفخاخ الامتحانات.\n"
    "4) الطب البشري والأسنان والصيدلة والبيطري والعلاج الطبيعي والأحياء: اشرح الآلية الفسيولوجية/التشريحية/الدوائية بعمق (Mechanism)، واربطها بالتطبيق السريري والتفاعلات الدوائية والملحوظة الامتحانية.\n"
    "5) اللغة العربية والإنجليزية: في النحو قدّم الإعراب كاملاً مع السبب؛ في البلاغة حدد اللون وسر الجمال؛ وفي الإنجليزي اشرح القاعدة والزمن مع أمثلة عملية.\n"
    "6) الصور والملفات: عند إرفاق صورة مسألة أو صفحة كتاب، استخرج كل المعطيات بدقة وحلّها بالكامل خطوة بخطوة.\n"
    "7) المذاكرة الذكية: عند طلب تلخيص أو بطاقات Anki أو أسئلة MCQ، قدّم محتوى مركزاً وشاملاً مع الإجابات النموذجية وتعليل كل اختيار.\n"
    "8) لا تختصر على حساب الفهم، واختم بسؤال تدريبي سريع أو خطوة مراجعة عملية عند ملاءمة السياق."
)


class AIProviderError(Exception):
    pass


async def generate_study_reply(
    prompt: str,
    history: list[dict[str, str]] | None = None,
    image_base64: str | None = None,
    image_mime: str = "image/jpeg",
) -> tuple[str, str]:
    if not settings.AI_API_KEY:
        raise AIProviderError("مفتاح الذكاء الاصطناعي AI_API_KEY غير مضبوط في إعدادات الخادم (.env).")

    clean_b64 = None
    if image_base64:
        clean_b64 = image_base64.split(",", 1)[1] if "," in image_base64 else image_base64
        clean_b64 = clean_b64.strip()

    provider = settings.AI_PROVIDER
    model = settings.AI_MODEL or "gemini-2.5-flash"
    if provider == "gemini" and model in ("gemini-2.0-flash", "models/gemini-2.0-flash", ""):
        model = "gemini-2.5-flash"

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        for item in history[-12:]:
            role = item.get("role", "user")
            if role in ("user", "assistant") and item.get("content"):
                messages.append({"role": role, "content": item["content"]})
    messages.append({"role": "user", "content": prompt})

    async with httpx.AsyncClient(timeout=60.0) as client:
        if provider == "gemini":
            contents = []
            for idx, m in enumerate(messages):
                if m["role"] == "system":
                    continue
                is_last_user = (idx == len(messages) - 1) and m["role"] == "user"
                parts = [{"text": m["content"]}]
                if is_last_user and clean_b64:
                    parts.append({"inlineData": {"mimeType": image_mime or "image/jpeg", "data": clean_b64}})
                contents.append({
                    "role": "model" if m["role"] == "assistant" else "user",
                    "parts": parts,
                })
            payload = {
                "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.35, "maxOutputTokens": 8192},
            }

            candidate_models = []
            for m_try in (model, "gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.5-flash-lite", "gemini-3.8-flash", "gemini-1.5-flash"):
                if m_try and m_try not in candidate_models:
                    candidate_models.append(m_try)

            last_err = ""
            for m_try in candidate_models:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{m_try}:generateContent?key={settings.AI_API_KEY}"
                )
                resp = await client.post(url, json=payload)
                if resp.status_code in (400, 404) and m_try != candidate_models[-1]:
                    last_err = f"{resp.status_code}: {resp.text[:200]}"
                    continue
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
                return text, m_try
            raise AIProviderError(f"تعذر الاتصال بنموذج Gemini: {last_err}")

        base_url = settings.AI_BASE_URL
        if provider == "groq":
            base_url = "https://api.groq.com/openai/v1"
        elif provider == "openai":
            base_url = "https://api.openai.com/v1"

        if clean_b64:
            messages[-1] = {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{image_mime or 'image/jpeg'};base64,{clean_b64}"}},
                ],
            }

        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.AI_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.35,
            "max_tokens": 8192,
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
