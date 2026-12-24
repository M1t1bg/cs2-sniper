import asyncio
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import edge_tts
import requests

def get_cs2_bot_status() -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    host = "api." + "github.com"
    url = f"https://{host}/repos/{repo}/actions/runs?per_page=5"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        res = requests.get(url, headers=headers, timeout=10).json()
        runs = res.get("workflow_runs", [])
        if not runs:
            return "No recent CS2 sniper runs found."
        success_count = sum(1 for r in runs if r.get("conclusion") == "success")
        last_status = runs[0].get("conclusion") or runs[0].get("status")
        return (
            f"Out of the last {len(runs)} scheduled sniper scans, "
            f"{success_count} succeeded. The latest scan status is {last_status}."
        )
    except Exception as e:
        return f"Could not fetch sniper status: {e}"

def generate_english_briefing(raw_stats: str) -> str:
    sofia_now = datetime.now(ZoneInfo("Europe/Sofia"))
    time_str = sofia_now.strftime("%I:%M %p")

    prompt = (
        f"You are my CS2 skin trading assistant giving me a voice update at {time_str} Bulgarian time. "
        f"Speak in natural, conversational English for about 20 seconds (no bullet points, no markdown, no emojis). "
        f"Give me a quick update on our CS2 sniper bot using these stats: {raw_stats}. "
        f"End with a short motivating sign-off."
    )

    try:
        models_host = "models." + "github.ai"
        models_url = f"https://{models_host}/inference/chat/completions"
        res = requests.post(
            models_url,
            headers={
                "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                "Content-Type": "application/json",
            },
            json={
                "model": "openai/gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 150,
            },
            timeout=15,
        )
        data = res.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return f"Hey Alex! Quick CS2 sniper update at {time_str}. {raw_stats} Keep hunting those deals!"

async def create_voice_file(text: str, filename: str = "briefing.mp3"):
    communicate = edge_tts.Communicate(text, "en-US-AndrewNeural")
    await communicate.save(filename)

def send_telegram_voice(audio_path: str, caption_text: str):
    bot_token = os.environ["TG_BOT_TOKEN"]
    chat_id = os.environ["TG_CHAT_ID"]
    tg_host = "api." + "telegram.org"
    url = f"https://{tg_host}/bot{bot_token}/sendVoice"

    with open(audio_path, "rb") as audio:
        res = requests.post(
            url,
            data={"chat_id": chat_id, "caption": caption_text},
            files={"voice": audio},
            timeout=30,
        )
    print("Telegram response:", res.json())

if __name__ == "__main__":
    stats = get_cs2_bot_status()
    spoken_script = generate_english_briefing(stats)
    print("Speaking:", spoken_script)
    asyncio.run(create_voice_file(spoken_script))
    send_telegram_voice("briefing.mp3", spoken_script)
