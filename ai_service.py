```python
import httpx
from config import settings

SYSTEM_PROMPT = (
    "أنت المساعد الذكي داخل تطبيق Study Quest لمساعدة الطلاب في المذاكرة. "
    "أجب بالعربية الواضحة والمختصرة، واشرح المفاهيم خطوة بخطوة، واقترح أسئلة مراجعة عملية عند الحاجة."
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
    model = settings.AI_MODEL
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        for item in history[-6:]:
            role = item.get("role", "user")
            if role in ("user", "assistant") and item.get("content"):
                messages.append({"role": role, "content": item["content"]})
    messages.append({"role": "user", "content": prompt})

    async with httpx.AsyncClient(timeout=60.0) as client:
        if provider == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={settings.AI_API_KEY}"
            )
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
                "generationConfig": {"temperature": 0.5, "maxOutputTokens": 1400},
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
            "temperature": 0.5,
            "max_tokens": 1400,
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
```
