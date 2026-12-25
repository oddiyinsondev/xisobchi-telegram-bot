from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: str
    # elevenlabs: cloud service, needs a key. gigaam: free model on this machine (pip install ".[local-voice]").
    # auto: elevenlabs if there is a key, else gigaam if it is installed, else voice is off and the bot says so.
    stt_provider: Literal["auto", "elevenlabs", "gigaam", "off"] = "auto"
    elevenlabs_api_key: str = ""
    anthropic_api_key: str = ""  # empty: the built-in rule-based extractor is used
    database_url: str = "sqlite+aiosqlite:///xisobot.db"

    voice_idle_minutes: float = 10  # gigaam: give its 1.6 GB of memory back after this long without voice; 0: never
    stt_model: str = "scribe_v3"
    stt_base_url: str = "https://api.elevenlabs.io"
    llm_model: str = "claude-opus-5-6"
    llm_effort: str = "medium"

    # Speech confidence, 0..1. Tune with scripts/voice_eval.py on real recordings.
    hopeless_confidence: float = 0.40  # below this the message is refused
    min_transcript_confidence: float = 0.60  # below this the user confirms every amount
    min_word_confidence: float = 0.50

    max_voice_seconds: int = 600
    timezone: str = "Asia/Tashkent"
    allowed_user_ids: list[int] = []  # empty: anyone who finds the bot can use it

    webapp_url: str = ""  # public https address of the Web App, shown as the bot's menu button
    cloudflared: str = ""  # path to cloudflared: opens a temporary public address for testing
    web_host: str = "0.0.0.0"
    web_port: int = 8080

    # Click, from the merchant cabinet. Its Prepare and Complete addresses are <WEBAPP_URL>/click/prepare and
    # /click/complete, so it needs a permanent WEBAPP_URL.
    click_service_id: str = ""
    click_merchant_id: str = ""
    click_secret_key: str = ""

    # The admin site: subscribers and broadcasts. By default it opens only on this computer.
    admin_host: str = "127.0.0.1"
    admin_port: int = 8766  # 0: off
    media_dir: str = "media"  # pictures of broadcasts
    log_file: str = "xisobot.log"  # empty: only the console
