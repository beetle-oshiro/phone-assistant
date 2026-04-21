import os
import psycopg2
from dotenv import load_dotenv

# .env を読み込む
load_dotenv()

# DATABASE_URL を取得
database_url = os.getenv("DATABASE_URL")

# DB接続
conn = psycopg2.connect(database_url)

print("接続成功！")

conn.close()