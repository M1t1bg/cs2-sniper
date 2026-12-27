import asyncio
import html
import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo
import edge_tts
from gtts import gTTS
import requests

DEALS_FILE = "deals_log.json"
ORDINALS = ["First deal", "Second deal", "Third deal", "Fourth deal", "Fifth deal"]

def format_spoken_euros(amount: float) -> str:
    total_cents = int(round(amount * 100))
    euros = total_cents // 100
    cents = total_cents % 100
    euro_word = "euro" if euros == 1 else "euros"
    if cents == 0:
        return f"{euros} {euro_word}"
    cent_word = "cent" if cents == 1 else "cents"
    return f"{euros} {euro_word} and {cents} {cent_word}"

def clean_for_speech(text: str) -> str:
    text = text.replace("_", " ")
    def replace_decimal(match):
        val = float(match.group(0))
        return format_spoken_euros(val)
    text = re.sub(r"\b\d+\.\d{1,2}\b", replace_decimal, text)
    return re.sub(r"\s+", " ", text).strip()

def get_todays_deals_list() -> list:
    now_sofia = datetime.now(ZoneInfo("Europe/Sofia"))
    today_str = now_sofia.strftime("%Y-%m-%d")

    if not os.path.exists(DEALS_FILE):
        return []

    try:
        with open(DEALS_FILE, "r", encoding="utf-8") as f:
            all_deals = json.load(f)
    except Exception:
        return []

    return [d for d in all_deals if d.get("date") == today_str]

def build_spoken_summary(todays_deals: list) -> str:
    if not todays_deals:
        return "Total deals found today: 0. The sniper bot scanned the markets today, and no items met the discount target yet."

    total = len(todays_deals)
    total_saved = sum(d["ref_eur"] - d["price_eur"] for d in todays_deals)
    spoken_saved = format_spoken_euros(total_saved)

    lines = [f"Total deals found today: {total}. Potential total savings: {spoken_saved}."]
    for idx, d in enumerate(todays_deals[:5]):
        label = ORDINALS[idx]
        spoken_price = format_spoken_euros(d["price_eur"])
        spoken_ref = format_spoken_euros(d["ref_eur"])
        discount_int = round(d["discount_pct"])
        clean_name = d["name"].replace("_", " ")
        lines.append(
            f"{label}: {clean_name} on {d['market']} for {spoken_price}, "
            f"reference price {spoken_ref}, {discount_int} percent off, found at {d['time']}."
        )
    return "\n".join(lines)

def build_highlighted_caption(todays_deals: list, spoken_script: str) -> str:
    if not todays_deals:
        return html.escape(spoken_script)

    total = len(todays_deals)
    total_saved = sum(d["ref_eur"] - d["price_eur"] for d in todays_deals)

    header = (
        f"🎯 <b>CS2 Sniper Briefing</b> ({total} deals today | "
        f"Savings: <code>€{total_saved:.2f}</code>)\n\n"
    )

    deal_lines = []
    for idx, d in enumerate(todays_deals[:5]):
        label = ORDINALS[idx]
        safe_name = html.escape(d["name"].replace("_", " "))
        safe_market = html.escape(str(d["market"]))
        price_str = f"€{float(d['price_eur']):.2f}"
        ref_str = f"€{float(d['ref_eur']):.2f}"
        disc = round(d["discount_pct"])
        # Bold highlights the item name; <code> highlights the price in a distinct color/pill
        deal_lines.append(
            f"• <i>{label}:</i> <b>{safe_name}</b> — <code>{price_str}</code> "
            f"(Ref: {ref_str}, -{disc}% on {safe_market})"
        )

    caption = header + "\n".join(deal_lines)
    return caption[:1024]

def generate_english_briefing(deals_summary: str) -> str:
    sofia_now = datetime.now(ZoneInfo("Europe/Sofia"))
    time_str = sofia_now.strftime("%I:%M %p")

    prompt = (
        f"You are Dimitar's personal CS2 skin trading assistant sending a voice message at {time_str} Bulgarian time. "
        f"Start with 'Hey Dimitar!' and speak in natural, conversational English. "
        f"Do NOT use bullet points, markdown, underscores, symbols, emojis, or decimal points. "
        f"Always say currency naturally like '11 euros and 18 cents', never 'point' or 'underscore'. "
        f"Do NOT mention GitHub, scripts, or failures, and do NOT say 'keep hunting those deals'. "
        f"Report strictly on what our CS2 sniper bot found today across CSFloat, DMarket, and Waxpeer using this data:\n"
        f"{deals_summary}\n"
        f"State the total number of deals found today, then introduce each deal clearly starting with "
        f"'First deal...', 'Second deal...', 'Third deal...' with a short sentence pause between each one, "
        f"reading its item name, marketplace, price, reference price, and discount percentage. "
        f"End with 'Talk to you in the next update.'"
    )

    try:
        ai_host = ".".join(["models", "github", "ai"])
        ai_endpoint = f"https://{ai_host}/inference/chat/completions"
        res = requests.post(
            ai_endpoint,
            headers={
                "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                "Content-Type": "application/json",
            },
            json={
                "model": "openai/gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 300,
            },
            timeout=20,
        )
        data = res.json()
        raw_text = data["choices"][0]["message"]["content"].strip()
        return clean_for_speech(raw_text)
    except Exception:
        clean_fallback = deals_summary.replace("\n", " ")
        return clean_for_speech(
            f"Hey Dimitar! Here is your {time_str} CS2 sniper report. {clean_fallback} Talk to you in the next update."
        )

async def generate_male_voice(text: str, filename: str = "briefing.mp3"):
    communicate = edge_tts.Communicate(text, "en-US-BrianNeural", rate="+10%")
    await asyncio.wait_for(communicate.save(filename), timeout=20)

def send_telegram_voice(spoken_script: str, html_caption: str):
    bot_token = os.environ["TG_BOT_TOKEN"]
    chat_id = os.environ["TG_CHAT_ID"]
    tg_host = ".".join(["api", "telegram", "org"])
    tg_base = f"https://{tg_host}/bot{bot_token}"

    try:
        asyncio.run(generate_male_voice(spoken_script, "briefing.mp3"))
        print("Generated male neural voice (BrianNeural).")
    except Exception as e:
        print(f"Male voice timed out ({e}), falling back to gTTS...")
        tts = gTTS(text=spoken_script, lang="en", tld="com")
        tts.save("briefing.mp3")

    with open("briefing.mp3", "rb") as audio:
        res = requests.post(
            f"{tg_base}/sendVoice",
            data={
                "chat_id": chat_id,
                "caption": html_caption,
                "parse_mode": "HTML",
            },
            files={"voice": audio},
            timeout=30,
        )
    print("Telegram voice response:", res.json())

if __name__ == "__main__":
    todays_deals = get_todays_deals_list()
    deals_data = build_spoken_summary(todays_deals)
    spoken_script = generate_english_briefing(deals_data)
    html_caption = build_highlighted_caption(todays_deals, spoken_script)
    print("Speaking:", spoken_script)
    send_telegram_voice(spoken_script, html_caption)
