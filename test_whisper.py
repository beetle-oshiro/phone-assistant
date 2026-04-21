import os
import psycopg2
from dotenv import load_dotenv
from faster_whisper import WhisperModel

# .env 読み込み
load_dotenv()

# DB接続
conn = psycopg2.connect(os.getenv("DATABASE_URL"))
cur = conn.cursor()

# Whisperモデル
model = WhisperModel("tiny")

# 音声を文字起こし
segments, info = model.transcribe("test.m4a", language="ja")

text = ""
for segment in segments:
    text += segment.text

print("▼文字起こし結果")
print(text)

print("\n▼検索結果")

# DBから全データ取得
cur.execute("SELECT company_name, person_name FROM phone_contacts")
rows = cur.fetchall()

# 検索処理
for row in rows:
    company, name = row

    if company in text or name in text:
        print(f"候補：{company} の {name}さん")

# 接続終了
cur.close()
conn.close()