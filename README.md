# Xisobot

A Telegram bot that turns voice messages (or text) into income and expense records. It understands Uzbek in Latin and
Cyrillic script, Russian, and sentences that mix them. A Web App shows statistics by day (with a calendar), week, month and year,
the saved records and the language setting. `/stats` sends this month's totals in the chat.
The owner gets an admin site with subscriber numbers and broadcasts.

## Run it

You need Python 3.12 or later and ffmpeg.

    pip install -e ".[dev]"
    cp .env.example .env        # fill in BOT_TOKEN, ELEVENLABS_API_KEY and ANTHROPIC_API_KEY
    python -m xisobot

Voice works in one of two ways. With `ELEVENLABS_API_KEY` set, ElevenLabs is used. Without it, install the free
GigaAM model, which runs on this machine and sends no audio anywhere:

    pip install -e ".[local-voice]"      # PyTorch; needs about 2.3 GB of free memory and 6 GB of disk;
                                         # the first voice message downloads the model

The model runs in a process of its own (`stt_process.py`). It starts with a voice message, which then takes some seconds
longer, and gives its memory back after 10 minutes without voice (`VOICE_IDLE_MINUTES`). If memory is short, the bot says
that it cannot read the voice message and everything else keeps working.

One process runs both the bot and the Web App (port 8080). To open the Web App inside Telegram, serve port 8080 at a
public https address and put that address in `WEBAPP_URL`. For a
quick test, set `CLOUDFLARED` to the path of cloudflared instead: it opens a temporary address on every start. A `Dockerfile` is included.

The bot watches the temporary address. If it stops working, the bot opens a new one and updates its buttons.

Tables and new nullable columns are added at start. Any other change to the schema needs a migration.

On Windows, `start-xisobot.vbs` runs everything without a window and opens the admin site; `stop-xisobot.vbs` stops it.
Both expect a `.venv` in this folder. Messages go to `xisobot.log`.

## Admin site

http://127.0.0.1:8766 (`ADMIN_PORT`), made with Django in `xisobot/admin`. On the first visit you choose a login and
password. To make a new password, or if you forget it: delete the row in the `auth_user` table and visit again.

- **Subscribers:** totals, growth, activity, languages, search, and who blocked the bot. Users' expenses are not shown.
- **Broadcasts:** text, one picture and one link button, to everyone or to one language. Test it on yourself, send it
  now or at a set time, watch the progress, stop it. The bot sends about 20 messages a second and never repeats one
  after a restart (`xisobot/broadcast.py`).

- **Payments:** the price, the length of a period, the free days and the switch for paid mode; who pays, who is on the
  free days, who stopped; money by day. On a subscriber's page you can add days by hand.

It listens only on the computer that runs the bot. To open it from elsewhere, put it behind https with your own domain
first; do not just set `ADMIN_HOST=0.0.0.0`. With PostgreSQL it also needs `pip install "psycopg[binary]"`.

## Paid subscription

Everything is free until you switch paid mode on in the admin site. New people then get the free days (3) from the day they
join, earlier ones from the day of the switch. After that, the Web App shows only the payment screen and the chat answers
only with the price; records are kept (`xisobot/billing.py`).

Until Click is connected, paid mode cannot be switched on. The Web App can show the payment screen as a demo, which takes no
money and closes nothing; the admin site has a switch for it.

Payments go through Click's SHOP API. In the merchant cabinet (merchant.click.uz) set these addresses, then put
`CLICK_SERVICE_ID`, `CLICK_MERCHANT_ID` and `CLICK_SECRET_KEY` in `.env`:

    Prepare:  https://<your address>/click/prepare
    Complete: https://<your address>/click/complete

Click needs an address that never changes, so the temporary cloudflared address is not enough. Telegram's rules ask for
Telegram Stars when a bot sells digital services: https://telegram.org/tos/bot-developers (6.2).

## What happens to a voice message

1. The bot downloads it, and converts it with ffmpeg only if the speech service can't read the format.
2. ElevenLabs Scribe (`stt.py`) or the local GigaAM model (`stt_local.py`) detects the language and transcribes it.
   GigaAM writes each phrase both with digits and in words, and an amount on which the two differ is asked about.
3. Claude proposes transactions from the transcript. If Claude can't be reached, simple built-in rules do. (`extract.py`)
4. A separate parser, with no AI in it, reads the amounts from the same transcript. (`amounts.py`)
5. The bot shows a card. The user saves, corrects or cancels. (`service.py`)

An amount is accepted only when Claude and the parser agree and the words were heard clearly. In every other case the
bot asks: "50 so'm" (or 50 000?), "50-60 ming", "taxminan 50 ming", "миллион двести", a number missing from the
transcript, or a language the speech service wasn't sure of. Nothing is saved before the user presses Save.

The original transcript is stored next to a normalized one and is shown in the Web App's transaction details.

## Languages

Speech has no alphabet: the same Uzbek sentence sounds identical in Latin and Cyrillic. For voice, the script follows
the transcript unless the user picks a language in `/language` or in the Web App, and that choice always wins.

## Tests

    python -m pytest

The tests imitate the outside services. To run them on PostgreSQL, set `TEST_DATABASE_URL` to an empty database.

Before going live, also run the test with real voices: see [docs/voice-test.md](docs/voice-test.md).

## Changing parts

- Speech service: write a class with the `SpeechToText` interface in `stt.py`, and create it in `__main__.py`.
- Database: set `DATABASE_URL`. PostgreSQL and SQLite are both tested.
- AI model: set `LLM_MODEL`. The default, Claude Opus 5.6, needs 30-day data retention at Anthropic. If it declines a
  message by mistake, another Claude model answers automatically (the `fallbacks` setting in `extract.py`).
