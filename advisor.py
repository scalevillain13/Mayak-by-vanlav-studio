"""RuBERT semantic matching and evidence-based lead recommendations."""

from functools import lru_cache
import threading
from bs4 import BeautifulSoup
from audit import fetch
from runtime_assets import memory_asset

# The model ranks use cases, the server writes the pitch from a reviewed template.
TOPICS = {
    "booking": (
        "Записаться на приём, выбрать время визита, забронировать столик или номер онлайн.",
        "запись и напоминания",
        "как вы подтверждаете запись и напоминаете о визите",
        "автоматизировать подтверждения и напоминания",
    ),
    "orders": (
        "Оформить заказ, добавить товар в корзину, оплата и доставка покупок.",
        "обработка заказов",
        "как вы передаёте новые заказы в работу",
        "связать заказы с сайтом и уведомлять клиентов об изменении статуса",
    ),
    "support": (
        "Часто задаваемые вопросы и ответы. Консультация специалиста, помощь, служба поддержки.",
        "ответы на вопросы",
        "какие вопросы клиенты задают чаще всего",
        "настроить ИИ-ассистента по вашим материалам с передачей сложных вопросов сотруднику",
    ),
    "crm": (
        "Оставить заявку, заказать обратный звонок, запросить расчёт стоимости, заполнить форму.",
        "передача заявок в CRM",
        "где вы отслеживаете заявки и повторные звонки",
        "собирать обращения в CRM и напоминать менеджеру о следующем шаге",
    ),
    "site": (
        "Главная страница, контакты, адрес, об организации, новости компании, наши услуги.",
        "страница услуг",
        "как посетители находят цены и связываются с вами с телефона",
        "сделать страницу услуг с понятным переходом к заявке",
    ),
}
LOCK = threading.Lock()


@lru_cache(maxsize=1)
def model():
    import onnxruntime as rt
    from tokenizers import Tokenizer
    import numpy as np

    opts = rt.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    tokenizer = Tokenizer.from_str(memory_asset("tokenizer.json").decode())
    tokenizer.enable_truncation(max_length=80)
    tokenizer.enable_padding()
    session = rt.InferenceSession(
        memory_asset("model_optimized.onnx"), opts, providers=["CPUExecutionProvider"]
    )

    def encode(sentences):
        tokens = tokenizer.encode_batch(sentences)
        ids = np.array([t.ids for t in tokens], dtype=np.int64)
        masks = np.array([t.attention_mask for t in tokens], dtype=np.int64)
        vectors = session.run(
            None,
            {
                "input_ids": ids,
                "attention_mask": masks,
                "token_type_ids": np.zeros_like(ids),
            },
        )[0][:, 0, :]
        return vectors / np.maximum(
            np.linalg.norm(vectors, axis=1, keepdims=True), 1e-8
        )

    return encode, encode([v[0] for v in TOPICS.values()])


def phrases(r, shots):
    text = [s.pop("_headings", "") for s in shots]
    if not any(text) and r["site"]:
        try:
            body, _ = fetch(r["site"] if "://" in r["site"] else "https://" + r["site"])
            soup = BeautifulSoup(body, "html.parser")
            text = [
                " | ".join(
                    t.get_text(" ", strip=True)[:110]
                    for t in soup.select("title,h1,h2,h3,button,a")[:100]
                )
            ]
        except Exception:
            pass
    lines = list(
        dict.fromkeys(
            t.strip()
            for raw in text
            for t in raw.split("|")
            if 6 <= len(t.strip()) <= 110
        )
    )
    return lines[:32]


def intelligence(r, shots):
    lines = phrases(r, shots)
    result = r["result"]
    with LOCK:
        encode, prototypes = model()
        vectors = encode(lines or [r["niche"] + " · " + r["name"]])
        similarity = vectors @ prototypes.T
        # Relative to the general company page topic to reduce generic matches.
        confidence = (similarity[:, :-1] - similarity[:, 4:]).max(axis=0)
        for i, key in enumerate(("book", "cart", "faq", "form")):
            if result.get(key):
                confidence[i] += 0.09
        best = int(confidence.argmax())
    topic = list(TOPICS)[best] if lines and confidence[best] > 0.045 else "site"
    reasons = []
    if lines and topic != "site":
        phrase = lines[int((similarity[:, best] - similarity[:, 4]).argmax())]
        reasons.append("На странице встречается «" + phrase[:85] + "».")
    elif not r["site"]:
        reasons.append("Сайт не указан в справочнике. Сначала уточните его адрес.")
    elif not lines:
        reasons.append("Не удалось получить текст сайта. Рекомендация предварительная.")
    else:
        reasons.append("По тексту страницы нет явного запроса на автоматизацию.")
    problems = []
    for s in shots:
        device = "На телефоне" if s["width"] < 600 else "На компьютере"
        if s["length"] < 100:
            reasons.append(device + " страница загрузилась не полностью.")
            continue
        if s["overflow"]:
            problems.append(device + " контент выходит за ширину экрана.")
        if s.get("small", 0) >= 3:
            problems.append(device + " есть мелкий текст в первом экране.")
        if s.get("tinyTargets", 0) >= 3:
            problems.append(device + " проверьте размер кнопок и ссылок.")
        if not s["cta"]:
            problems.append(
                device + " проверьте, видна ли кнопка обращения без прокрутки."
            )
        if s["broken"]:
            reasons.append(device + " часть фото не загрузилась при проверке.")
    if problems or len(result.get("flags", [])) >= 2:
        topic = "site"
    if result.get("flags"):
        reasons.append(result["flags"][0] + ".")
    if shots and not problems and all(s["length"] >= 100 for s in shots):
        reasons.append(
            "Явных проблем с шириной экрана, текстом и кнопками не обнаружено."
        )
    _, label, question, offer = TOPICS[topic]
    if not r["site"]:
        question = "есть ли у вас отдельный сайт с услугами и контактами"
    score = 20 if r["phone"] else 15 if r["email"] else 10 if r["social"] else 0
    score += 30 if not r["site"] else min(40, len(result.get("flags", [])) * 20)
    score += min(25, len(problems) * 10) + min(
        20, sum(bool(result.get(k)) for k in ("book", "form", "faq", "cart")) * 7
    )
    if lines and confidence[best] > 0.045:
        score += 15
    if "Не найдено" in (r["ya"], r["gis"]):
        score += 10
    pitch = f"Здравствуйте! Я из студии Vanlav. Пишу по поводу «{r['name']}». Подскажите, {question}? Можем {offer}. Если актуально, пришлю короткий план."
    return dict(
        score=min(100, score),
        summary="Тема для разговора — "
        + label
        + ". "
        + " ".join(reasons + problems[:4]),
        pitch=pitch,
    )
