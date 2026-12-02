# cc_checker_bot.py
import re
import os
import aiohttp
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]

# ─── Luhn Algorithm ───────────────────────────────────────────────
def luhn_check(card_number: str) -> bool:
    digits = [int(d) for d in card_number if d.isdigit()]
    if len(digits) < 13 or len(digits) > 19:
        return False
    total = 0
    reverse = digits[::-1]
    for i, d in enumerate(reverse):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0

# ─── Card Brand Detection ─────────────────────────────────────────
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
    headers = {"Accept-Version": "3"}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status == 200:
                    return await resp.json()
    except Exception:
        pass
    return {}

# ─── Format Card Number ───────────────────────────────────────────
def format_card(raw: str) -> str | None:
    cleaned = re.sub(r"[\s\-]", "", raw)
    if not cleaned.isdigit():
        return None
    if len(cleaned) < 13 or len(cleaned) > 19:
        return None
    return cleaned

# ─── Parse Input ──────────────────────────────────────────────────
def parse_cc_input(text: str) -> dict | None:
    text = text.strip()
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

# ─── Build Result Message ─────────────────────────────────────────
def build_result(parsed: dict, luhn: bool, bin_data: dict) -> str:
    card   = parsed["card"]
    masked = card[:6] + "x" * (len(card) - 10) + card[-4:]
    brand  = detect_brand(card)

    luhn_status  = "✅ Valid" if luhn else "❌ Invalid"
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

# ─── Handlers ─────────────────────────────────────────────────────
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = (
        "👾 *CC Checker Bot*\n\n"
        "Card इस format में भेजो:\n"
        "`4111111111111111`\n"
        "`4111111111111111|12|26|123`\n"
        "`4111111111111111 12 2026 123`\n\n"
        "Luhn check + BIN info मिलेगी।"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")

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

# ─── Main ─────────────────────────────────────────────────────────
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help",  start))
    app.add_handler(CommandHandler("chk",   check))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, check))
    print("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()
