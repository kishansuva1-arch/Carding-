# cc_checker_bot.py
import re
import os
import random
import asyncio
import aiohttp
from io import BytesIO
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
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
    """Given digits without check digit, returns full valid card number."""
    digits = [int(d) for d in partial]
    # append placeholder
    digits.append(0)
    total = 0
    for i, d in enumerate(digits[::-1]):
        if i % 2 == 0:  # check digit position (index 0 from right) skipped
            continue
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    check = (10 - (total % 10)) % 10
    digits[-1] = check
    return "".join(str(d) for d in digits)

# ─── BIN Generator ────────────────────────────────────────────────
def generate_cc(bin_prefix: str, length: int = 16) -> str:
    """Generate one luhn-valid CC from a BIN prefix."""
    pad_len = length - 1 - len(bin_prefix)
    if pad_len < 0:
        pad_len = 0
    middle = "".join([str(random.randint(0, 9)) for _ in range(pad_len)])
    partial = bin_prefix + middle
    return luhn_complete(partial)

def random_expiry():
    month = str(random.randint(1, 12)).zfill(2)
    year  = str(random.randint(26, 30))
    return month, year

def random_cvv(length: int = 3) -> str:
    return "".join([str(random.randint(0, 9)) for _ in range(length)])

def generate_batch(bin_prefix: str, count: int = 1000) -> list[dict]:
    cards = []
    seen  = set()
    attempts = 0
    while len(cards) < count and attempts < count * 5:
        attempts += 1
        cc = generate_cc(bin_prefix)
        if cc in seen:
            continue
        seen.add(cc)
        m, y = random_expiry()
        cvv  = random_cvv(4 if bin_prefix.startswith("3") else 3)
        cards.append({"card": cc, "month": m, "year": y, "cvv": cvv})
    return cards

# ─── VBV Check ────────────────────────────────────────────────────
def check_vbv(card: str, bin_data: dict) -> str:
    bin6 = card[:6]
    if bin6 in NON_VBV_PREFIXES:
        return "🟢 Non-VBV"
    if bin_data.get("prepaid"):
        return "🟢 Non-VBV (Prepaid)"
    card_type = bin_data.get("type", "").lower()
    scheme    = bin_data.get("scheme", "").lower()
    if card_type == "debit" and scheme in ["visa", "mastercard"]:
        return "🟡 Likely Non-VBV (Debit)"
    brand = bin_data.get("brand", "").lower()
    if any(x in brand for x in ["corporate", "business", "purchasing"]):
        return "🟢 Non-VBV (Corporate)"
    return "🔴 VBV / 3DS Likely"

# ─── Brand Detection ──────────────────────────────────────────────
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
    url     = f"https://lookup.binlist.net/{bin_number[:8]}"
    headers = {"Accept-Version": "3"}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status == 200:
                    return await resp.json()
    except Exception:
        pass
    return {}

# ─── Format / Parse ───────────────────────────────────────────────
def format_card(raw: str) -> str | None:
    cleaned = re.sub(r"[\s\-]", "", raw)
    if not cleaned.isdigit():
        return None
    if len(cleaned) < 13 or len(cleaned) > 19:
        return None
    return cleaned

def parse_cc_input(text: str) -> dict | None:
    text  = text.strip()
    parts = re.split(r"[|\s/]+", text)
    if not parts:
        return None
    card = format_card(parts[0])
    if not card:
        return None
    return {
        "card":  card,
        "month": parts[1] if len(parts) > 1 else "??",
        "year":  parts[2] if len(parts) > 2 else "????",
        "cvv":   parts[3] if len(parts) > 3 else "???",
    }

def build_result(parsed: dict, luhn: bool, bin_data: dict) -> str:
    card   = parsed["card"]
    masked = card[:6] + "x" * (len(card) - 10) + card[-4:]
    brand  = detect_brand(card)

    luhn_status  = "✅ Valid" if luhn else "❌ Invalid"
    vbv_status   = check_vbv(card, bin_data)
    scheme       = bin_data.get("scheme", "?").upper()
    card_type    = bin_data.get("type", "?").capitalize()
    card_brand   = bin_data.get("brand", brand)
    prepaid      = "Yes" if bin_data.get("prepaid") else "No"
    bank_name    = bin_data.get("bank", {}).get("name", "?")
    bank_city    = bin_data.get("bank", {}).get("city", "")
    bank_url     = bin_data.get("bank", {}).get("url", "")
    country_name = bin_data.get("country", {}).get("name", "?")
    country_flag = bin_data.get("country", {}).get("emoji", "")
    country_cur  = bin_data.get("country", {}).get("currency", "?")

    lines = [
        f"💳 `{masked}`",
        f"",
        f"**Luhn:** {luhn_status}",
        f"**3DS/VBV:** {vbv_status}",
        f"**Brand:** {card_brand or brand}",
        f"**Scheme:** {scheme}",
        f"**Type:** {card_type}",
        f"**Prepaid:** {prepaid}",
        f"",
        f"**Expiry:** {parsed['month']}/{parsed['year']}",
        f"**CVV:** {parsed['cvv']}",
        f"",
        f"**Bank:** {bank_name}" + (f" — {bank_city}" if bank_city else ""),
        f"**Country:** {country_flag} {country_name} ({country_cur})",
    ]
    if bank_url:
        lines.append(f"**URL:** {bank_url}")
    return "\n".join(lines)

# ─── /gen Handler ─────────────────────────────────────────────────
async def gen(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    args = ctx.args
    if not args:
        await update.message.reply_text(
            "❓ Usage: `/gen <BIN>`\nExample: `/gen 414720`",
            parse_mode="Markdown",
        )
        return

    raw_bin = args[0].strip()
    if not raw_bin.isdigit() or len(raw_bin) < 6:
        await update.message.reply_text("❌ BIN kam se kam 6 digits ka hona chahiye.")
        return

    count = 1000
    status_msg = await update.message.reply_text(
        f"⚙️ BIN `{raw_bin}` ke liye {count} CCs generate ho rahi hain...\n"
        f"Phir luhn check hoga. Thoda wait karo.",
        parse_mode="Markdown",
    )

    # generate
    batch = generate_batch(raw_bin, count)

    # luhn filter (should all pass, but double-check)
    valid = [c for c in batch if luhn_check(c["card"])]

    # BIN lookup once for info
    bin_data     = await bin_lookup(raw_bin)
    scheme       = bin_data.get("scheme", "?").upper()
    card_type    = bin_data.get("type", "?").capitalize()
    bank_name    = bin_data.get("bank", {}).get("name", "?")
    country_name = bin_data.get("country", {}).get("name", "?")
    country_flag = bin_data.get("country", {}).get("emoji", "")
    vbv_status   = check_vbv(raw_bin + "0" * 10, bin_data)

    # build file content
    lines = []
    lines.append(f"# BIN: {raw_bin}")
    lines.append(f"# Scheme: {scheme} | Type: {card_type}")
    lines.append(f"# Bank: {bank_name}")
    lines.append(f"# Country: {country_flag} {country_name}")
    lines.append(f"# VBV Status: {vbv_status}")
    lines.append(f"# Total Generated: {len(valid)}")
    lines.append(f"# Format: CC|MM|YY|CVV")
    lines.append("")
    for c in valid:
        lines.append(f"{c['card']}|{c['month']}|{c['year']}|{c['cvv']}")

    file_content = "\n".join(lines).encode("utf-8")
    file_obj     = BytesIO(file_content)
    file_obj.name = f"gen_{raw_bin}.txt"

    summary = (
        f"✅ *Done!*\n\n"
        f"🔢 BIN: `{raw_bin}`\n"
        f"💳 Scheme: {scheme} | {card_type}\n"
        f"🏦 Bank: {bank_name}\n"
        f"🌍 Country: {country_flag} {country_name}\n"
        f"🛡 VBV: {vbv_status}\n"
        f"📦 Generated: `{len(valid)}` valid CCs\n\n"
        f"File neeche hai 👇"
    )

    await status_msg.delete()
    await update.message.reply_text(summary, parse_mode="Markdown")
    await update.message.reply_document(
        document=file_obj,
        filename=f"gen_{raw_bin}.txt",
        caption=f"📄 {len(valid)} luhn-valid CCs | BIN: {raw_bin}",
    )

# ─── /chk Handler ─────────────────────────────────────────────────
async def check(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if text.lower().startswith("/chk"):
        text = text[4:].strip()

    parsed = parse_cc_input(text)
    if not parsed:
        await update.message.reply_text(
            "❓ Format सही नहीं। Card number भेजो, साथ में `|mm|yy|cvv` optional है।",
            parse_mode="Markdown",
        )
        return

    await update.message.reply_text("🔍 Checking...", parse_mode="Markdown")

    luhn     = luhn_check(parsed["card"])
    bin_data = await bin_lookup(parsed["card"])
    result   = build_result(parsed, luhn, bin_data)

    await update.message.reply_text(result, parse_mode="Markdown")

# ─── /start + /help ───────────────────────────────────────────────
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = (
        "👾 *CC Checker + Generator Bot*\n\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "🔍 *Check a card:*\n"
        "`/chk 4111111111111111|12|26|123`\n"
        "Ya seedha card number bhejo\n\n"
        "⚙️ *Generate from BIN:*\n"
        "`/gen 414720`\n"
        "1000 luhn-valid CCs generate hogi\n"
        "aur .txt file milegi\n"
        "━━━━━━━━━━━━━━━━━━━━━"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")

# ─── Main ─────────────────────────────────────────────────────────
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help",  start))
    app.add_handler(CommandHandler("chk",   check))
    app.add_handler(CommandHandler("gen",   gen))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, check))
    print("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()
