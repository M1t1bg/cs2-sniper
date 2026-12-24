import json
import os
import time
import urllib.request
import urllib.parse
from datetime import datetime
from zoneinfo import ZoneInfo
from nacl.signing import SigningKey

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
CSFLOAT_API_KEY = os.environ["CSFLOAT_API_KEY"]
DMARKET_PUBLIC_KEY = os.environ["DMARKET_PUBLIC_KEY"]
DMARKET_SECRET_KEY = os.environ["DMARKET_SECRET_KEY"]
WAXPEER_API_KEY = os.environ["WAXPEER_API_KEY"]

TARGET_DISCOUNT_PCT = 20.0
MIN_PRICE_EUR = 0.50
SEEN_FILE = "seen.json"
DEALS_FILE = "deals_log.json"

def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r") as f:
            return set(json.load(f))
    return set()

def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(list(seen)[-2500:], f)

def log_deal(market, name, p_eur, r_eur, disc):
    deals = []
    if os.path.exists(DEALS_FILE):
        try:
            with open(DEALS_FILE, "r", encoding="utf-8") as f:
                deals = json.load(f)
        except Exception:
            deals = []

    now_sofia = datetime.now(ZoneInfo("Europe/Sofia"))
    deals.append({
        "timestamp": now_sofia.isoformat(),
        "date": now_sofia.strftime("%Y-%m-%d"),
        "time": now_sofia.strftime("%H:%M"),
        "market": market,
        "name": name,
        "price_eur": round(p_eur, 2),
        "ref_eur": round(r_eur, 2),
        "discount_pct": round(disc, 1),
    })

    with open(DEALS_FILE, "w", encoding="utf-8") as f:
        json.dump(deals[-200:], f, ensure_ascii=False, indent=2)

def get_eur_rate():
    try:
        url = "https://open.er-" + "api" + ".com/v6/latest/USD"
        with urllib.request.urlopen(url, timeout=10) as resp:
            return float(json.loads(resp.read().decode())["rates"]["EUR"])
    except Exception:
        return 0.92

def send_telegram(market, name, p_eur, r_eur, disc, link, fv="N/A"):
    if "souvenir" in name.lower():
        return
    log_deal(market, name, p_eur, r_eur, disc)
    tg_url = "https://" + f"api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    msg = f"🔥 <b>{disc:.1f}% OFF on {market}!</b>\n\n🔫 <b>{name}</b>\n💶 Price: <b>€{p_eur:.2f}</b> (Ref: €{r_eur:.2f})\n🎯 Float: {fv}\n\n👉 <a href='{link}'>Click Here to Buy</a>"
    payload = json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}).encode()
    req = urllib.request.Request(tg_url, data=payload, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print(f"[Telegram Error] {e}")

def check_csfloat(seen, rate):
    csf_host = "cs" + "float" + ".com"
    url = f"https://{csf_host}/api/v1/listings?limit=50&sort_by=most_recent&type=buy_now"
    req = urllib.request.Request(url, headers={"Authorization": CSFLOAT_API_KEY, "Accept": "application/json", "User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode())
            for item in (payload.get("data", payload) if isinstance(payload, dict) else payload):
                if item.get("type") == "auction":
                    continue
                lid = f"csf_{item.get('id')}"
                if lid in seen:
                    continue
                p_eur = (item.get("price", 0) / 100.0) * rate
                r_eur = (item.get("reference", {}).get("predicted_price", 0) / 100.0) * rate
                if p_eur < MIN_PRICE_EUR or r_eur <= 0:
                    continue
                disc = ((r_eur - p_eur) / r_eur) * 100
                if disc >= TARGET_DISCOUNT_PCT:
                    seen.add(lid)
                    info = item.get("item", {})
                    send_telegram("CSFloat", info.get("market_hash_name", "Unknown"), p_eur, r_eur, disc, f"https://{csf_host}/item/{item.get('id')}", round(info.get("float_value", 0), 5))
    except Exception as e:
        print(f"[CSFloat Error] {e}")

def check_dmarket(seen, rate):
    dm_api, dm_web = "api." + "dmarket" + ".com", "d" + "market" + ".com"
    path = "/marketplace-api/v2/offers?game_id=a8db&limit=50&currency=USD"
    ts = str(int(time.time()))
    sig = SigningKey(bytes.fromhex(DMARKET_SECRET_KEY)[:32]).sign(f"GET{path}{ts}".encode()).signature.hex()
    req = urllib.request.Request(f"https://{dm_api}{path}", headers={"X-Api-Key": DMARKET_PUBLIC_KEY.lower(), "X-Sign-Date": ts, "X-Request-Sign": f"dmar ed25519 {sig}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            for item in data.get("Items", data.get("objects", [])):
                iid = f"dm_{item.get('OfferID') or item.get('itemId')}"
                if iid in seen:
                    continue
                p_obj, s_obj = item.get("Price") or item.get("price") or {}, item.get("SuggestedPrice") or item.get("suggestedPrice") or {}
                p_usd = float(p_obj["Amount"]) if "Amount" in p_obj else int(p_obj.get("USD", 0)) / 100.0
                r_usd = float(s_obj["Amount"]) if "Amount" in s_obj else int(s_obj.get("USD", 0)) / 100.0
                p_eur, r_eur = p_usd * rate, r_usd * rate
                if p_eur < MIN_PRICE_EUR or r_eur <= 0:
                    continue
                disc = ((r_eur - p_eur) / r_eur) * 100
                if disc >= TARGET_DISCOUNT_PCT:
                    seen.add(iid)
                    name = item.get("Title") or item.get("title") or "Unknown"
                    fv = (item.get("Attributes") or item.get("extra") or {}).get("floatValue", "N/A")
                    send_telegram("DMarket", name, p_eur, r_eur, disc, f"https://{dm_web}/ingame-items/item-list/csgo-skins?title={urllib.parse.quote(name)}", fv)
    except Exception as e:
        print(f"[DMarket Error] {e}")

def check_waxpeer(seen, rate):
    wp_host, wp_web = "api.wax" + "peer" + ".com", "wax" + "peer" + ".com"
    url = f"https://{wp_host}/v1/get-items-list?api={WAXPEER_API_KEY}&game=csgo&skip=0&limit=50&sort=DESC&order=date"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            for item in data.get("items", []):
                iid = f"wp_{item.get('item_id')}"
                if iid in seen:
                    continue
                p_eur = (item.get("price", 0) / 1000.0) * rate
                r_eur = (item.get("steam_price", 0) / 1000.0) * rate
                if p_eur < MIN_PRICE_EUR or r_eur <= 0:
                    continue
                disc = ((r_eur - p_eur) / r_eur) * 100
                if disc >= TARGET_DISCOUNT_PCT:
                    seen.add(iid)
                    name = item.get("name", "Unknown")
                    link = f"https://{wp_web}/csgo/{name.lower().replace(' ', '-').replace('|', '')}"
                    send_telegram("Waxpeer", name, p_eur, r_eur, disc, link, item.get("float", "N/A"))
    except Exception as e:
        print(f"[Waxpeer Error] {e}")

if __name__ == "__main__":
    seen = load_seen()
    rate = get_eur_rate()
    check_csfloat(seen, rate)
    check_dmarket(seen, rate)
    check_waxpeer(seen, rate)
    save_seen(seen)
    print("Cloud scan finished.")
