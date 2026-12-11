import io
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
import requests
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

TOKEN = os.getenv("TOKEN", "9259602354:AAGmbfvBt4yvyhpQxopgMPe24fPrGDr2pTk")
ARCHIVE_ITEM_ID = "20240123_20240123_1024"
OFFSET = 7
MAX_RETRIES = 3

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format: str, *args) -> None:
        return


def start_health_server() -> None:
    if os.getenv("ENABLE_WEB_SERVER", "0") != "1":
        return
    port = int(os.getenv("PORT", "8080"))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Health server listening on port %s", port)


def build_page_url(page_number: int) -> str:
    archive_page = page_number + OFFSET
    return (
        f"https://archive.org/download/{ARCHIVE_ITEM_ID}/"
        f"page/n{archive_page}/mode/1up"
    )


def fetch_page_image(page_number: int) -> bytes:
    url = build_page_url(page_number)
    headers = {"User-Agent": "Mozilla/5.0"}
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(url, headers=headers, timeout=30)
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "")
            if "image" not in content_type.lower():
                raise ValueError(f"Unexpected content type: {content_type}")
            return response.content
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Fetch error on page %s (attempt %s/%s): %s",
                page_number,
                attempt,
                MAX_RETRIES,
                exc,
            )
            if attempt < MAX_RETRIES:
                time.sleep(2 * attempt)

    raise RuntimeError(f"Failed to fetch page {page_number}: {last_error}")


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text(
            "Send a Quran page number (starting from 1) to get the page image."
        )


async def handle_page_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    raw_text = update.message.text.strip()
    if not raw_text.isdigit():
        await update.message.reply_text("Please send a valid positive page number.")
        return

    page_number = int(raw_text)
    if page_number < 1:
        await update.message.reply_text("Page number must be 1 or greater.")
        return

    status_msg = await update.message.reply_text("Loading page...")

    try:
        image_bytes = fetch_page_image(page_number)
        photo_file = io.BytesIO(image_bytes)
        photo_file.name = f"page_{page_number}.jpg"

        await update.message.reply_photo(
            photo=photo_file,
            caption=f"Page {page_number}",
        )
        await status_msg.edit_text("Sent")
    except Exception as exc:
        logger.error("Send error for page %s: %s", page_number, exc)
        await status_msg.edit_text(f"Failed to load page {page_number}.")


def main() -> None:
    if not TOKEN or TOKEN == "YOUR_BOT_TOKEN_HERE":
        raise ValueError("Set your Telegram bot token in TOKEN or environment variable TOKEN.")

    start_health_server()
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_page_request))

    print("Bot is running...", flush=True)
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
