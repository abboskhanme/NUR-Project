"""Tizim sozlamalari katalogi — Instagram AI agenti (.env) ni UI'dan boshqarish.

Bu — QAYSI kalitlar tahrirlanishi mumkinligining yagona manbai. Qiymatlar
`system_settings` jadvalида (DB) saqlanadi; tashqi agent ularni ERP'dan
avtomatik oladi (X-Agent-Key bilan) va ishlab turgan holda qo'llaydi.

Xavfli infratuzilma sozlamalari (DATABASE_URL, SECRET_KEY, AGENT_INGEST_KEY)
bu yerга ATAYIN kiritilmagan — ular faqat .env orqali. AGENT_INGEST_KEY esa
agentning ERP bilan bog'lanish (bootstrap) kaliti — uni bu yerda boshqarish
aylanma bog'liqlik/lockout xavfini tug'diradi.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SettingItem:
    key: str
    label: str
    group: str
    secret: bool = False
    type: str = "text"          # text | password | number | select | textarea
    options: tuple[str, ...] = ()
    placeholder: str = ""
    help: str = ""
    # hidden=True — UI'da KO'RINMAYDI (odam kiritmaydi), lekin agent uni
    # `/agent-config` orqali baribir oladi. Masalan «Ulash» tugmasi avtomatik
    # to'ldiradigan token/ID lar: ularni ekranda ko'rsatish faqat chalg'itadi.
    hidden: bool = False
    # local=True — ERP'ning O'Z sozlamasi (tashqi agentga yuborilmaydi).
    # Masalan ERP Telegram botining tokeni: uni agent bilmasligi kerak.
    local: bool = False


GROUPS: dict[str, str] = {
    "ai": "Sun'iy intellekt (AI)",
    "knowledge": "Bilim bazasi",
    "instagram": "Instagram (Meta)",
    "telegram": "Telegram bildirishnoma",
    "tg_sales": "Telegram AI yordamchisi",
    "erp_bot": "ERP Telegram boti",
    "wa_bridge": "Telegram → WhatsApp",
    "wa_ai": "WhatsApp AI yordamchisi",
    "ombor": "Kirim-chiqim (ombor nazorati)",
    "general": "Umumiy",
}

CATALOG: tuple[SettingItem, ...] = (
    # --- AI ---
    SettingItem("AI_PROVIDER", "AI provayder", "ai", type="select",
                options=("claude", "gemini"),
                help="Jonli sotuvda Claude (sifatli), arzon test uchun Gemini."),
    SettingItem("ANTHROPIC_API_KEY", "Anthropic (Claude) API kaliti", "ai", secret=True),
    SettingItem("CLAUDE_MODEL", "Claude modeli", "ai", placeholder="claude-opus-5",
                help="Arzonroq variantlar: claude-sonnet-5, claude-haiku-4-5"),
    SettingItem("GEMINI_API_KEY", "Gemini API kaliti", "ai", secret=True),
    SettingItem("GEMINI_MODEL", "Gemini modeli", "ai", placeholder="gemini-2.5-flash"),
    SettingItem("AI_MAX_TOKENS", "Javob uzunligi (max token)", "ai", type="number",
                help="2048 dan pastga tushirmang — fikrlash ham shu limitdan yeydi."),
    SettingItem("AI_EFFORT", "Fikrlash darajasi", "ai", type="select",
                options=("low", "medium", "high"),
                help="Sotuv javobi qisqa — «low» tez va arzon."),

    # --- Bilim bazasi (agent shu ma'lumot asosida javob beradi) ---
    SettingItem(
        "KB_COMPANY", "Kompaniya haqida", "knowledge", type="textarea",
        placeholder="NUR — ... bilan shug'ullanamiz. Ish vaqti: ...\nManzil: ...\nAloqa: ...",
        help="Nima ish qilasiz, ish vaqti, manzil, aloqa raqamlari, ijtimoiy tarmoqlar.",
    ),
    SettingItem(
        "KB_PRODUCTS", "Mahsulotlar va narxlar", "knowledge", type="textarea",
        placeholder="- Kotyol 50L — 1 200 000 so'm, mavjud\n- Kotyol 100L — buyurtma asosida\n- ...",
        help="Har bir mahsulot: nomi, hajm/o'lcham, narx, mavjudlik. Agent faqat shu narxlarni aytadi.",
    ),
    SettingItem(
        "KB_DELIVERY", "Yetkazib berish, to'lov, kafolat", "knowledge", type="textarea",
        placeholder="Yetkazib berish: Toshkent bo'ylab bepul, viloyatlarga ...\nTo'lov: naqd/karta/bo'lib to'lash\nKafolat: 1 yil",
        help="Yetkazish hududlari va narxi, muddat, to'lov turlari, kafolat shartlari, o'rnatish.",
    ),
    SettingItem(
        "KB_FAQ", "Ko'p so'raladigan savol-javoblar", "knowledge", type="textarea",
        placeholder="S: O'rnatib berasizmi?\nJ: Ha, ustalarimiz bepul o'rnatadi.\n\nS: Qancha vaqtda tayyor?\nJ: 2-3 kun.",
        help="Har bir savolni 'S:' va javobni 'J:' bilan yozing. Iloji boricha ko'proq savolni qamrab oling.",
    ),
    SettingItem(
        "KB_RULES", "Muloqot qoidalari (ixtiyoriy)", "knowledge", type="textarea",
        placeholder="- Doim samimiy va qisqa yoz.\n- Aksiya: shu hafta 10% chegirma.\n- Narxni bilmasang, operatorga o'tkaz.",
        help="Agent uslubi, joriy aksiyalar, va NIMA deyish MUMKIN EMASligi.",
    ),

    # --- Instagram ---
    SettingItem("IG_VERIFY_TOKEN", "Webhook verify token", "instagram", secret=True,
                help="O'zingiz o'ylab topasiz; Meta webhook sozlashда kiritiladi."),
    SettingItem("IG_APP_ID", "Instagram App ID", "instagram",
                help="Meta App > Instagram > API setup with Instagram login."),
    SettingItem("IG_APP_SECRET", "Instagram App Secret", "instagram", secret=True,
                help="Xuddi shu yerdan. Webhook imzosini tekshirishda ham ishlatiladi."),
    SettingItem("AGENT_PUBLIC_URL", "Agentning tashqi manzili", "instagram",
                placeholder="https://domeningiz.uz/agent",
                help="«Ulash» tugmasi va webhook shu manzil orqali ishlaydi (HTTPS shart)."),
    # Quyidagilarni «Ulash» tugmasi avtomatik to'ldiradi — UI'da ko'rinmaydi.
    SettingItem("IG_ACCESS_TOKEN", "Access token", "instagram", secret=True, hidden=True),
    SettingItem("IG_USER_ID", "Instagram User ID", "instagram", hidden=True),
    # Akkauntning o'z ID'si va username'i — agent webhook'da O'Z izohini
    # tanish uchun ishlatadi (aks holda o'ziga javob berib halqaga tushadi).
    SettingItem("IG_ACCOUNT_ID", "Instagram Account ID", "instagram", hidden=True),
    SettingItem("IG_USERNAME", "Instagram username", "instagram", hidden=True),
    SettingItem("IG_TOKEN_ISSUED_AT", "Token olingan sana", "instagram", hidden=True),
    SettingItem("GRAPH_API_VERSION", "Graph API versiyasi", "instagram",
                placeholder="v23.0", hidden=True),

    # --- Telegram ---
    SettingItem("TELEGRAM_BOT_TOKEN", "Bot token (agent boti)", "telegram", secret=True),
    SettingItem("TELEGRAM_CHAT_ID", "Chat ID (bildirishnoma oluvchi)", "telegram",
                placeholder="123456789, 987654321",
                help="Bir nechta oluvchi bo'lsa vergul bilan ajrating. Har bir oluvchi "
                     "avval agent botiga /start bosgan bo'lishi shart."),
    SettingItem("DAILY_REPORT_TIME", "Kunlik hisobot vaqti", "telegram", placeholder="20:00"),

    # --- Telegram AI yordamchisi (shaxsiy chatlarga javob beradi) ---
    # Bu bot AGENT tomonida ishlaydi: ERP boti va bildirishnoma botidan
    # ALOHIDA token bo'lishi shart, aks holda webhook/polling to'qnashadi.
    SettingItem(
        "TG_SALES_BOT_TOKEN", "Bot token (AI yordamchi)", "tg_sales", secret=True,
        help="BotFather'dan YANGI bot oching. Telegram → Sozlamalar → Business → "
             "Chatbots bo'limida shu botni ulasangiz, u shaxsiy chatlaringizga "
             "siz nomingizdan javob beradi.",
    ),
    SettingItem(
        "TG_SALES_ENABLED", "AI javob yoqilganmi", "tg_sales", type="select",
        options=("ha", "yo'q"),
        help="«yo'q» qilsangiz bot xabarlarni qabul qiladi-yu, javob bermaydi.",
    ),
    SettingItem(
        "TG_WEBHOOK_SECRET", "Webhook maxfiy kaliti", "tg_sales", secret=True,
        help="O'zingiz o'ylab topasiz (masalan 20 ta tasodifiy belgi). Telegram "
             "har so'rovda shuni yuboradi — begona so'rovlar rad etiladi.",
    ),
    # Bot menyusidagi salomlashish matni — «Bot menyusi» sahifasidan tahrirlanadi
    # (`telegram` ruxsati bilan), agent uni `/bot-menu/agent` orqali oladi.
    SettingItem(
        "TG_MENU_GREETING", "Menyu salomlashish matni", "tg_sales",
        type="textarea", hidden=True, local=True,
    ),
    SettingItem(
        "TG_API_BASE", "Telegram API manzili", "tg_sales", hidden=True,
        placeholder="https://api.telegram.org",
        help="Local Bot API server ishlatilsa o'zgartiriladi (katta fayllar uchun).",
    ),

    # --- ERP Telegram boti (agentники EMAS: alohida jarayon, ERP bazasi bilan
    # ishlaydi — servis lokatsiyasi, mijoz buyurtmasi, kunlik hisobot) ---
    SettingItem(
        "ERP_BOT_TOKEN", "Bot token", "erp_bot", secret=True, local=True,
        help="BotFather'dan olingan token. Saqlagach bot ~30 soniyada o'zi "
             "qayta ulanadi. Instagram agenti bilan bir xil bot bo'lsa — "
             "o'sha tokenning aynan o'zini qo'ying.",
    ),
    SettingItem(
        "ERP_BOT_USERNAME", "Bot foydalanuvchi nomi", "erp_bot", local=True,
        placeholder="nurtechno_bot",
        help="@ belgisisiz. Servis arizasidagi «Botga o'tish» havolasi shundan yasaladi.",
    ),
    SettingItem(
        "ERP_BOT_ADMIN_CHAT_IDS", "Hisobot oluvchilar (chat ID)", "erp_bot", local=True,
        placeholder="123456789, 987654321",
        help="Kunlik hisobot va yangi buyurtma xabari shu chat'larga boradi. "
             "Chat ID ni bilish uchun botga /id yuboring.",
    ),
    SettingItem(
        "ERP_BOT_REPORT_TIME", "Kunlik hisobot vaqti", "erp_bot", local=True,
        placeholder="23:50",
        help="HH:MM ko'rinishida, vaqt mintaqasi bo'yicha. Kun yakunidagi vaqt "
             "(masalan 23:50) tavsiya etiladi. Yarim tundan keyin qo'ysangiz, "
             "hisobot avtomatik ravishda endigina tugagan kun bo'yicha yig'iladi.",
    ),
    SettingItem(
        "ERP_BOT_NOTIFY_NEW_ORDER", "Yangi buyurtmada darhol xabar", "erp_bot",
        local=True, type="select", options=("ha", "yo'q"),
    ),

    # --- Kirim-chiqim (ombor nazorati): Telegram ogohlantirishlari ---
    # Xabarlar «ERP Telegram boti» orqali «Hisobot oluvchilar» ga yuboriladi.
    SettingItem(
        "OMBOR_ALERTS_ENABLED", "Ogohlantirishlar yoqilganmi", "ombor", local=True,
        type="select", options=("ha", "yo'q"),
        help="Kam/ortiq kelgan yuk, katta chiqim, kam qolgan detal, kamomad va "
             "har qanday storno haqida botdan xabar boradi.",
    ),
    SettingItem(
        "OMBOR_ALERT_ISSUE_UZS", "Katta chiqim chegarasi (so'm)", "ombor", local=True,
        type="number", placeholder="5000000",
        help="Bitta chiqim hujjatining qiymati shundan oshsa xabar boradi "
             "(USD kunlik kurs bo'yicha so'mga o'giriladi). Bo'sh — 5 000 000.",
    ),
    SettingItem(
        "OMBOR_PENDING_LOADS", "«Kutilayotgan yuk» bosqichi", "ombor", local=True,
        type="select", options=("yo'q", "ha"),
        help="«ha» — «Ta'minot qarzlari»da yozilgan xarid omborchi sanab qabul qilishini "
             "kutadi. «yo'q» (sukut) — tovar to'g'ridan-to'g'ri «Ta'minot → Kirim»da yoziladi.",
    ),
    SettingItem(
        "OMBOR_STARTED_AT", "Kirim-chiqim ishga tushgan vaqt", "ombor",
        hidden=True, local=True,
        help="Migratsiya yozadi. Shundan keyingi Ta'minot xaridlari "
             "«kutilayotgan yuk» bo'lib omborchi tasdiqlashini kutadi.",
    ),

    # --- Telegram kanal postini WhatsApp'ga ko'chirish ---
    # WhatsApp KANALIGA to'g'ridan-to'g'ri yozadigan rasmiy API yo'q, shuning
    # uchun post kanal admini bo'lgan xodimning raqamiga yuboriladi — u bir
    # marta "Forward" qilib kanalga qo'yadi.
    SettingItem(
        "WA_ENABLED", "Ko'prik yoqilganmi", "wa_bridge", local=True,
        type="select", options=("ha", "yo'q"),
        help="«ha» bo'lsa Telegram kanaldagi yangi postlar navbatga tushadi.",
    ),
    SettingItem(
        "WA_BRIDGE_BOT_TOKEN", "Telegram bot token (kanalni o'qiydi)", "wa_bridge",
        secret=True, local=True,
        help="ALOHIDA bot oching va uni Telegram kanalingizga ADMIN qiling. "
             "Boshqa botlarning tokenini qo'ymang — to'qnashadi.",
    ),
    SettingItem(
        "WA_SOURCE_CHANNEL_ID", "Kanal ID (ixtiyoriy)", "wa_bridge", local=True,
        placeholder="-1001234567890",
        help="Bo'sh qoldirsangiz, bot admin bo'lgan barcha kanallardan oladi.",
    ),
    SettingItem(
        "WA_DELAY_MINUTES", "Kechikish (daqiqa)", "wa_bridge", local=True,
        type="number", placeholder="60",
        help="Telegramga tashlangandan keyin shuncha vaqtdan so'ng WhatsApp'ga yuboriladi.",
    ),
    # Bu uchtasi AI yordamchisiga ham kerak (mijozga javob yuborish) — shuning
    # uchun `local` EMAS: agent ularni `/agent-config` orqali oladi.
    SettingItem(
        "WA_PHONE_NUMBER_ID", "WhatsApp Phone Number ID", "wa_bridge",
        help="Meta App → WhatsApp → API Setup sahifasidan olinadi.",
    ),
    SettingItem(
        "WA_ACCESS_TOKEN", "WhatsApp access token", "wa_bridge", secret=True,
        help="Doimiy (System User) token bo'lishi tavsiya etiladi — vaqtinchalisi 24 soatda tugaydi.",
    ),
    SettingItem(
        "WA_TARGET_NUMBERS", "Qabul qiluvchi raqamlar", "wa_bridge", local=True,
        placeholder="+998901112233, +998901112244",
        help="Kanal admini bo'lgan xodim(lar) raqami. Post shularga boradi, "
             "ular forward qilib kanalga qo'yadi.",
    ),
    SettingItem(
        "WA_TEMPLATE_NAME", "Shablon nomi (oyna yopilganda)", "wa_bridge", local=True,
        placeholder="nur_post_tayyor",
        help="Meta'da tasdiqlangan utility shablon. Xodim 24 soatdan beri javob "
             "yozmagan bo'lsa, avval shu shablon yuboriladi.",
    ),
    SettingItem(
        "WA_TEMPLATE_LANG", "Shablon tili", "wa_bridge", local=True,
        placeholder="uz", hidden=True,
    ),
    SettingItem(
        "WA_GRAPH_VERSION", "Graph API versiyasi", "wa_bridge",
        placeholder="v23.0", hidden=True,
    ),
    SettingItem(
        "WA_TG_API_BASE", "Telegram API manzili", "wa_bridge", local=True,
        placeholder="https://api.telegram.org", hidden=True,
        help="Local Bot API server ishlatilsa (20 MB dan katta videolar uchun).",
    ),

    # --- WhatsApp AI yordamchisi (mijoz yozganda AI o'zi javob beradi) ---
    # Instagram/Telegram bilan BIR XIL AI, bir xil bilim bazasi va bir xil
    # suhbat xotirasi. Raqam va token yuqoridagi «Telegram → WhatsApp»
    # guruhidan olinadi (WA_PHONE_NUMBER_ID / WA_ACCESS_TOKEN).
    SettingItem(
        "WA_AI_ENABLED", "AI javob yoqilganmi", "wa_ai", type="select",
        options=("ha", "yo'q"),
        help="«ha» bo'lsa WhatsApp raqamingizga yozgan mijozga AI o'zi javob "
             "beradi. «yo'q» — xabarlar faqat Leadlar bo'limiga tushadi.",
    ),
    SettingItem(
        "WA_VERIFY_TOKEN", "Webhook verify token", "wa_ai", secret=True,
        help="O'zingiz o'ylab topasiz. Meta App → WhatsApp → Configuration → "
             "Webhook sozlashda aynan shuni kiritasiz. Callback URL: "
             "https://<domeningiz>/agent/webhook/whatsapp — «messages» "
             "maydoniga obuna bo'ling.",
    ),
    SettingItem(
        "WA_APP_SECRET", "App Secret (imzo tekshiruvi)", "wa_ai", secret=True,
        help="Meta App → Settings → Basic. Bo'sh qoldirsangiz Instagram App "
             "Secret ishlatiladi (bitta ilova bo'lsa shunday bo'ladi).",
    ),

    # --- Umumiy ---
    SettingItem("COMPANY_NAME", "Kompaniya nomi", "general"),
    SettingItem("BOT_PAUSE_HOURS", "Operator aralashgach bot pauzasi (soat)", "general",
                type="number",
                help="Siz telefondan qo'lda javob yozsangiz, bot shu suhbatda shuncha soat jim turadi."),
    SettingItem(
        "CMT_LIMIT_PER_POST", "Izoh javobi chegarasi (bitta post, 10 daqiqada)",
        "general", type="number", placeholder="30",
        help="Halqadan himoya. Chegaradan oshgan izoh TASHLANMAYDI — oyna "
             "bo'shagach avtomatik javob beriladi va Telegramga xabar keladi.",
    ),
    SettingItem(
        "CMT_LIMIT_TOTAL", "Izoh javobi chegarasi (jami, 10 daqiqada)",
        "general", type="number", placeholder="100",
    ),
    SettingItem("DEDUP_TTL", "Takror xabar bloki (soniya)", "general",
                type="number", hidden=True),
    SettingItem("TIMEZONE", "Vaqt mintaqasi", "general", placeholder="Asia/Tashkent"),
)

CATALOG_BY_KEY: dict[str, SettingItem] = {item.key: item for item in CATALOG}
ALLOWED_KEYS: frozenset[str] = frozenset(CATALOG_BY_KEY)
# Tashqi agentga (`/agent-config`) yuboriladigan kalitlar — ERP'ning o'z
# sozlamalari (local=True) bundan tashqarida qoladi.
AGENT_KEYS: tuple[SettingItem, ...] = tuple(i for i in CATALOG if not i.local)
