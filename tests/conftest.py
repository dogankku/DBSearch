import os

# Ayarlar import sırasında okunur; testler ayrı bir SQLite dosyası kullansın.
os.environ["DATABASE_URL"] = "sqlite:///./test_flow.db"
os.environ["TELEGRAM_BOT_TOKEN"] = ""
