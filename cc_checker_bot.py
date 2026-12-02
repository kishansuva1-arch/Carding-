# cc_checker_bot.py
import re
import os
import random
import aiohttp
from io import BytesIO
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]

NON_VBV_PREFIXES = [
    "400115", "400563", "400906", "401053", "401178", "402361",
    "403764", "404588", "405412", "406123", "407158", "408234",
    "409312", "410001", "411090", "412167", "413245", "414322",
    "415401", "416478", "417556", "418634", "419712", "420789",
    "421867", "422945", "424023", "425101", "426178", "427256",
    "428334", "429412", "430489", "431567", "432645", "433723",
    "434801", "435878", "436956", "438034", "439112", "440189",
    "441267", "442345", "443423", "444501", "445578", "446656",
    "447734", "448812", "449889", "450967", "452045", "453123",
    "454201", "455278", "456356", "457434", "458512", "459589",
    "460667", "461745", "462823", "463901", "464978", "466056",
    "467134", "468212", "469289", "470367", "471445", "472523",
    "473601", "474678", "475756", "476834", "477912", "478989",
    "480067", "481145", "482223", "483301", "484378", "485456",
    "486534", "487612", "488689", "489767", "490845", "491923",
    "493001", "494078", "495156", "496234", "497312", "498389",
    "499467", "400229", "401147", "402065", "403983", "404901",
    "405819", "406737", "407655", "408573", "409491", "410409",
    "411327", "412245", "413163", "414081", "415999", "416917",
    "417835", "418753", "419671", "420589", "421507", "422425",
    "423343", "424261", "425179", "426097", "427015", "428933",
    "429851", "430769", "431687", "432605", "433523", "434441",
    "435359", "436277", "437195", "438113", "439031", "440949",
    "441867", "442785", "443703", "444621", "445539", "446457",
    "447375", "448293", "449211", "450129", "451047", "452965",
    "453883", "454801", "455719", "456637", "457555", "458473",
    "459391", "460309", "461227", "462145", "463063", "463981",
    "464899", "465817", "466735", "467653", "468571", "469489",
]

# ─── State tracking for awaiting input ────────────────────────────
user_state: dict[int, str] = {}

# ─── Luhn ─────────────────────────────────────────────────────────
def luhn_check(card_number: str) -> bool:
    digits = [int(d) for d in card_number if d.isdigit()]
    if len(digits) < 13 or len(digits) > 19:
        return False
    total = 0
    for i, d in enumerate(digits[::-1]):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0

def luhn_complete(partial: str) -> str:
    digits = [int(d) for d in partial]
    digits.append(0)
    total = 0
    for i, d in enumerate(digits[::-1]):
        if i == 0:
            continue
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    digits[-1] = (10 - (total % 10)) % 10
    return "".join(str(d) for d in digits)

# ─── Generator ────────────────────────────────────────────────────
def generate_cc(bin_prefix: str, length: int = 16) -> str:
    pad_len = length - 1 - len(bin_prefix)
    if pad_len < 0:
        pad_len = 0
    middle  = "".join([str(random.randint(0, 9)) for _ in range(pad_len)])
    partial = bin_prefix + middle
    return luhn_complete(partial)

def random_expiry():
    return str(random.randint(1, 12)).zfill(2), str(random.randint(26, 30))

def random_cvv(amex: bool = False) -> str:
    return "".join([str(random.randint(0, 9)) for _ in range(4 if amex else 3)])

def generate_batch(bin_prefix: str, count: int = 1000) -> list[dict]:
    is_amex = bin_prefix.startswith("3")
    cards, seen, attempts = [], set(), 0
    while len(cards) < count and attempts < count * 5:
        attempts += 1
        cc = generate_cc(bin_prefix)
        if cc in seen:
            continue
        seen.add(cc)
        m, y = random_expiry()
        cards.append({"card": cc, "month": m, "year": y, "cvv": random_cvv(is_amex)})
    return cards

# ─── VBV ──────────────────────────────────────────────────────────
def check_vbv(card: str, bin_data: dict) -> str:
    if card[:6] in NON_VBV_PREFIXES:
        return "🟢 Non-VBV"
    if bin_data.get("prepaid"):
        return "🟢 Non-VBV (Prepaid)"
    if bin_data.get("type", "").lower() == "debit" and bin_data.get("scheme", "").lower() in ["visa", "mastercard"]:
        return "🟡 Likely Non-VBV (Debit)"
    brand = bin_data.get("brand", "").lower()
    if any(x in brand for x in ["corporate", "business", "purchasing"]):
        return "🟢 Non-VBV (Corporate)"
    return "🔴 VBV / 3DS Likely"

# ─── Brand ────────────────────────────────────────────────────────
def detect_brand(number: str) -> str:
    n = number.replace(" ", "").replace("-", "")
    patterns = {
        "Visa":        r"^4[0-9]{12}(?:[0-9]{3})?$",
        "Mastercard":  r"^5[1-5][0-9]{14}$|^2(2[2-9][1-9]|[3-6][0-9]{2}|7[01][0-9]|720)[0-9]{12}$",
        "Amex":        r"^3[47][0-9]{13}$",
        "Discover":    r"^6(?:011|5[0-9]{2})[0-9]{12}$",
        "JCB":         r"^(?:2131|1800|35\d{3})\d{11}$",
        "Diners Club": r"^3(?:0[0-5]|[68][0-9])[0-9]{11}$",
        "UnionPay":    r"^(62[0-9]{14,17})$",
        "Maestro":     r"^(?:5018|5020|5038|6304|6759|6761|6763)[0-9]{8,15}$",
        "Mir":         r"^220[0-4][0-9]{12}$",
    }
    for brand, pattern in patterns.items():
        if re.match(pattern, n):
            return brand
    return "Unknown"

# ─── BIN Lookup ───────────────────────────────────────────────────
async def bin_lookup(bin_number: str) -> dict:
    url = f"https://lookup.binlist.net/{bin_number[:8]}"
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, headers={"Accept-Version": "3"}, timeout=aiohttp.ClientTimeout(total=5)) as r:
                if r.status == 200:
                    return await r.json()
    except Exception:
        pass
    return {}

# ─── Parse CC ─────────────────────────────────────────────────────
def parse_cc_input(text: str) -> dict | None:
    parts = re.split(r"[|\s/]+", text.strip())
    if not parts:
        return None
    cleaned = re.sub(r"[\s\-]", "", parts[0])
    if not cleaned.isdigit() or not (13 <= len(cleaned) <= 19):
        return None
    return {
        "card":  cleaned,
        "month": parts[1] if len(parts) > 1 else "??",
        "year":  parts[2] if len(parts) > 2 else "????",
        "cvv":   parts[3] if len(parts) > 3 else "???",
    }

def build_result(parsed: dict, luhn: bool, bin_data: dict) -> str:
    card   = parsed["card"]
    masked = card[:6] + "x" * (len(card) - 10) + card[-4:]
    brand  = detect_brand(card)
    lines  = [
        f"💳 `{masked}`",
        f"",
        f"**Luhn:** {'✅ Valid' if luhn else '❌ Invalid'}",
        f"**3DS/VBV:** {check_vbv(card, bin_data)}",
        f"**Brand:** {bin_data.get('brand', brand)}",
        f"**Scheme:** {bin_data.get('scheme', '?').upper()}",
        f"**Type:** {bin_data.get('type', '?').capitalize()}",
        f"**Prepaid:** {'Yes' if bin_data.get('prepaid') else 'No'}",
        f"",
        f"**Expiry:** {parsed['month']}/{parsed['year']}",
        f"**CVV:** {parsed['cvv']}",
        f"",
        f"**Bank:** {bin_data.get('bank', {}).get('name', '?')}" +
            (f" — {bin_data.get('bank', {}).get('city', '')}" if bin_data.get('bank', {}).get('city') else ""),
        f"**Country:** {bin_data.get('country', {}).get('emoji', '')} "
            f"{bin_data.get('country', {}).get('name', '?')} "
            f"({bin_data.get('country', {}).get('currency', '?')})",
    ]
    if bin_data.get("bank", {}).get("url"):
        lines.append(f"**URL:** {bin_data['bank']['url']}")
    return "\n".join(lines)

# ─── Menu Keyboard ────────────────────────────────────────────────
def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔍 Check CC",      callback_data="menu_chk"),
            InlineKeyboardButton("⚙️ Generate BIN",  callback_data="menu_gen"),
        ],
        [
            InlineKeyboardButton("🤖 Auto Mode",     callback_data="menu_auto"),
            InlineKeyboardButton("ℹ️ Help",           callback_data="menu_help"),
        ],
    ])

def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Back", callback_data="menu_main")]
    ])

# ─── /start ───────────────────────────────────────────────────────
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    user_state.pop(uid, None)
    msg = (
        "👾 *CC Checker + Generator Bot*\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "Neeche se option choose karo 👇"
    )
    if update.message:
        await update.message.reply_text(msg, parse_mode="Markdown", reply_markup=main_menu_keyboard())
    else:
        await update.callback_query.edit_message_text(msg, parse_mode="Markdown", reply_markup=main_menu_keyboard())

# ─── Callback Handler ─────────────────────────────────────────────
async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q   = update.callback_query
    uid = q.from_user.id
    await q.answer()
    data = q.data

    if data == "menu_main":
        user_state.pop(uid, None)
        await q.edit_message_text(
            "👾 *CC Checker + Generator Bot*\n━━━━━━━━━━━━━━━━━━━━━\nNeeche se option choose karo 👇",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )

    elif data == "menu_chk":
        user_state[uid] = "awaiting_chk"
        await q.edit_message_text(
            "🔍 *Check CC*\n\n"
            "Card bhejo is format mein:\n"
            "`4111111111111111|12|26|123`\n"
            "Ya sirf number bhi chalega.",
            parse_mode="Markdown",
            reply_markup=back_keyboard(),
        )

    elif data == "menu_gen":
        user_state[uid] = "awaiting_gen"
        await q.edit_message_text(
            "⚙️ *Generate from BIN*\n\n"
            "BIN bhejo (minimum 6 digits):\n"
            "Example: `414720`\n\n"
            "1000 luhn-valid CCs generate hongi\naur .txt file milegi.",
            parse_mode="Markdown",
            reply_markup=back_keyboard(),
        )

    elif data == "menu_auto":
        user_state[uid] = "awaiting_auto"
        await q.edit_message_text(
            "🤖 *Auto Mode*\n\n"
            "BIN bhejo — bot khud:\n"
            "✅ 1000 CCs generate karega\n"
            "✅ Har CC luhn check karega\n"
            "✅ BIN info fetch karega\n"
            "✅ File mein save karke bhejega\n\n"
            "Example: `414720`",
            parse_mode="Markdown",
            reply_markup=back_keyboard(),
        )

    elif data == "menu_help":
        await q.edit_message_text(
            "ℹ️ *Help*\n\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            "🔍 *Check CC* — single card ka luhn + BIN + VBV check\n\n"
            "⚙️ *Generate BIN* — ek BIN se 1000 CCs banao\n\n"
            "🤖 *Auto Mode* — BIN do, baaki sab bot kare\n"
            "━━━━━━━━━━━━━━━━━━━━━\n\n"
            "*Commands:*\n"
            "`/chk <cc>` — card check\n"
            "`/gen <bin>` — generate\n"
            "`/auto <bin>` — auto mode\n"
            "`/start` — menu",
            parse_mode="Markdown",
            reply_markup=back_keyboard(),
        )

# ─── Message Router ───────────────────────────────────────────────
async def message_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid  = update.effective_user.id
    text = update.message.text.strip()
    state = user_state.get(uid)

    if state == "awaiting_chk":
        user_state.pop(uid, None)
        await handle_check_text(update, text)

    elif state in ("awaiting_gen", "awaiting_auto"):
        user_state.pop(uid, None)
        await handle_gen_text(update, text)

    else:
        # fallback — try to check as CC
        parsed = parse_cc_input(text)
        if parsed:
            await handle_check_text(update, text)
        else:
            await update.message.reply_text(
                "❓ Menu ke liye /start bhejo.",
                reply_markup=main_menu_keyboard(),
            )

# ─── Core: Check ──────────────────────────────────────────────────
async def handle_check_text(update: Update, text: str):
    parsed = parse_cc_input(text)
    if not parsed:
        await update.message.reply_text(
            "❌ Format galat hai.\n`4111111111111111|12|26|123`",
            parse_mode="Markdown",
        )
        return
    msg      = await update.message.reply_text("🔍 Checking...", parse_mode="Markdown")
    luhn     = luhn_check(parsed["card"])
    bin_data = await bin_lookup(parsed["card"])
    result   = build_result(parsed, luhn, bin_data)
    await msg.edit_text(result, parse_mode="Markdown", reply_markup=main_menu_keyboard())

# ─── Core: Generate ───────────────────────────────────────────────
async def handle_gen_text(update: Update, raw_bin: str):
    if not raw_bin.isdigit() or len(raw_bin) < 6:
        await update.message.reply_text("❌ BIN minimum 6 digits ka hona chahiye.")
        return

    msg = await update.message.reply_text(
        f"⚙️ `{raw_bin}` se 1000 CCs generate ho rahi hain...",
        parse_mode="Markdown",
    )

    batch    = generate_batch(raw_bin, 1000)
    valid    = [c for c in batch if luhn_check(c["card"])]
    bin_data = await bin_lookup(raw_bin)

    scheme       = bin_data.get("scheme", "?").upper()
    card_type    = bin_data.get("type", "?").capitalize()
    bank_name    = bin_data.get("bank", {}).get("name", "?")
    country_name = bin_data.get("country", {}).get("name", "?")
    country_flag = bin_data.get("country", {}).get("emoji", "")
    vbv_status   = check_vbv(raw_bin + "0" * 10, bin_data)

    lines = [
        f"# BIN: {raw_bin}",
        f"# Scheme: {scheme} | Type: {card_type}",
        f"# Bank: {bank_name}",
        f"# Country: {country_flag} {country_name}",
        f"# VBV: {vbv_status}",
        f"# Total: {len(valid)}",
        f"# Format: CC|MM|YY|CVV",
        "",
    ]
    for c in valid:
        lines.append(f"{c['card']}|{c['month']}|{c['year']}|{c['cvv']}")

    file_obj      = BytesIO("\n".join(lines).encode("utf-8"))
    file_obj.name = f"gen_{raw_bin}.txt"

    summary = (
        f"✅ *Done!*\n\n"
        f"🔢 BIN: `{raw_bin}`\n"
        f"💳 {scheme} | {card_type}\n"
        f"🏦 {bank_name}\n"
        f"🌍 {country_flag} {country_name}\n"
        f"🛡 {vbv_status}\n"
        f"📦 Generated: `{len(valid)}` CCs"
    )

    await msg.delete()
    await update.message.reply_text(summary, parse_mode="Markdown", reply_markup=main_menu_keyboard())
    await update.message.reply_document(
        document=file_obj,
        filename=f"gen_{raw_bin}.txt",
        caption=f"📄 {len(valid)} CCs | BIN: {raw_bin}",
    )

# ─── Command Handlers ─────────────────────────────────────────────
async def cmd_chk(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = " ".join(ctx.args).strip() if ctx.args else ""
    if text:
        await handle_check_text(update, text)
    else:
        user_state[update.effective_user.id] = "awaiting_chk"
        await update.message.reply_text(
            "🔍 Card bhejo:", parse_mode="Markdown", reply_markup=back_keyboard()
        )

async def cmd_gen(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw_bin = ctx.args[0].strip() if ctx.args else ""
    if raw_bin:
        await handle_gen_text(update, raw_bin)
    else:
        user_state[update.effective_user.id] = "awaiting_gen"
        await update.message.reply_text(
            "⚙️ BIN bhejo:", parse_mode="Markdown", reply_markup=back_keyboard()
        )

async def cmd_auto(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw_bin = ctx.args[0].strip() if ctx.args else ""
    if raw_bin:
        await handle_gen_text(update, raw_bin)
    else:
        user_state[update.effective_user.id] = "awaiting_auto"
        await update.message.reply_text(
            "🤖 BIN bhejo:", parse_mode="Markdown", reply_markup=back_keyboard()
        )

# ─── Main ─────────────────────────────────────────────────────────
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help",  start))
    app.add_handler(CommandHandler("chk",   cmd_chk))
    app.add_handler(CommandHandler("gen",   cmd_gen))
    app.add_handler(CommandHandler("auto",  cmd_auto))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_router))
    print("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()
