import asyncio
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import edge_tts
from gtts import gTTS
import requests

DEALS_FILE = "deals_log.json"

def get_todays_sniped_deals() -> str:
    now_sofia = datetime.now(ZoneInfo("Europe/Sofia"))
    today_str = now_sofia.strftime("%Y-%m-%d")

    if not os.path.exists(DEALS_FILE):
        return "TOTAL_DEALS: 0. No new deals have been logged yet since tracking started."

    try:
        with open(DEALS_FILE, "r", encoding="utf-8") as f:
            all_deals = json.load(f)
    except Exception:
        return "TOTAL_DEALS: 0. No deals logged yet."

    todays_deals = [d for d in all_deals if d.get("date") == today_str]

    if not todays_deals:
        return "TOTAL_DEALS: 0. The sniper bot scanned the markets today, and no items met the discount target yet."

    sorted_deals = sorted(todays_deals, key=lambda x: x.get("discount_pct", 0), reverse=True)
    total = len(sorted_deals)
    total_saved = round(sum(d["ref_eur"] - d["price_eur"] for d in sorted_deals), 2)

    lines = [f"TOTAL_DEALS: {total} deals found today. Potential total savings: {total_saved} euros."]
    for d in sorted_deals[:5]:
        lines.append(
            f"- {d['name']} on {d['market']} at {d['price_eur']} euros "
            f"(reference {d['ref_eur']} euros, {d['discount_pct']}% off, found at {d['time']})."
        )
    return "\n".join(lines)

def generate_english_briefing(deals_summary: str) -> str:
    sofia_now = datetime.now(ZoneInfo("Europe/Sofia"))
    time_str = sofia_now.strftime("%I:%M %p")

    prompt = (
        f"You are Dimitar's personal CS2 skin trading assistant sending a voice message at {time_str} Bulgarian time. "
        f"Start with 'Hey Dimitar!' and speak in natural, conversational English for about 25 to 35 seconds. "
        f"Do NOT use bullet points, markdown, symbols, or emojis. Do NOT mention GitHub, scripts, or failures. "
        f"Report strictly on what our CS2 sniper bot found today across CSFloat, DMarket, and Waxpeer using this data:\n"
        f"{deals_summary}\n"
        f"Mention the total number of deals found, read out the top items with their exact euro prices and discount percentages, "
        f"and end with a short motivating sign-off."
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
                "max_tokens": 220,
            },
            timeout=20,
        )
        data = res.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        clean_fallback = deals_summary.replace("\n", " ").replace("- ", "")
        return f"Hey Dimitar! Here is your {time_str} CS2 sniper report. {clean_fallback} Keep hunting those deals!"

async def generate_male_voice(text: str, filename: str = "briefing.mp3"):
    communicate = edge_tts.Communicate(text, "en-US-BrianNeural", rate="+10%")
    await asyncio.wait_for(communicate.save(filename), timeout=20)

def send_telegram_voice(caption_text: str):
    bot_token = os.environ["TG_BOT_TOKEN"]
    chat_id = os.environ["TG_CHAT_ID"]
    tg_host = ".".join(["api", "telegram", "org"])
    tg_base = f"https://{tg_host}/bot{bot_token}"

    try:
        asyncio.run(generate_male_voice(caption_text, "briefing.mp3"))
        print("Generated male neural voice (BrianNeural).")
    except Exception as e:
        print(f"Male voice timed out ({e}), falling back to gTTS...")
        tts = gTTS(text=caption_text, lang="en", tld="com")
        tts.save("briefing.mp3")

    with open("briefing.mp3", "rb") as audio:
        res = requests.post(
            f"{tg_base}/sendVoice",
            data={"chat_id": chat_id, "caption": caption_text[:1000]},
            files={"voice": audio},
            timeout=30,
        )
    print("Telegram voice response:", res.json())

if __name__ == "__main__":
    deals_data = get_todays_sniped_deals()
    spoken_script = generate_english_briefing(deals_data)
    print("Speaking:", spoken_script)
    send_telegram_voice(spoken_script)
