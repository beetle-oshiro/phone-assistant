import os
import json
import psycopg2
from dotenv import load_dotenv
from flask import Flask, render_template, request
from faster_whisper import WhisperModel
from openai import OpenAI

load_dotenv()

app = Flask(__name__)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
model = WhisperModel("tiny", compute_type="int8")

COMPANY_CONFIDENCE = 0.70
PERSON_CONFIDENCE = 0.50

# fallback 用の少し弱めの基準
WEAK_COMPANY_CONFIDENCE = 0.50
WEAK_PERSON_CONFIDENCE = 0.40


def get_connection():
    return psycopg2.connect(os.getenv("DATABASE_URL"))


def transcribe_audio(file):
    segments, _ = model.transcribe(file, language="ja")
    text = ""
    for segment in segments:
        text += segment.text
    return text


def fetch_contacts():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT company_name, person_name, department, gender, feature_note
        FROM phone_contacts
    """)
    rows = cur.fetchall()

    cur.close()
    conn.close()
    return rows


def build_company_people_map(rows):
    company_list = []
    company_people_map = {}

    for company, person, *_ in rows:
        if company not in company_list:
            company_list.append(company)

        if company not in company_people_map:
            company_people_map[company] = []

        if person not in company_people_map[company]:
            company_people_map[company].append(person)

    return company_list, company_people_map


def judge_with_chatgpt(raw_text, company_list, company_people_map):
    company_text = "、".join(company_list)

    response = client.chat.completions.create(
        model="gpt-5.4-mini",
        messages=[
            {
                "role": "system",
                "content": """あなたは電話取次ぎ用の判定アシスタントです。
必ずJSONだけを返してください。
候補にない会社名や人名を勝手に作らないでください。
曖昧な場合は confidence を低くしてください。

{
  "detected_company": "",
  "detected_person": "",
  "company_confidence": 0,
  "person_confidence": 0
}
"""
            },
            {
                "role": "user",
                "content": f"""文字起こし:
{raw_text}

会社候補:
{company_text}

会社ごとの人名:
{company_people_map}
"""
            }
        ]
    )

    result_text = response.choices[0].message.content.strip()
    print("result_text =", result_text)

    try:
        return json.loads(result_text)
    except:
        return {
            "detected_company": "",
            "detected_person": "",
            "company_confidence": 0,
            "person_confidence": 0
        }


def filter_contacts(rows, raw_text, result_json):
    results = []

    # まずは通常の confidence 基準で検索キーを決める
    search_company = ""
    search_person = ""

    if result_json.get("company_confidence", 0) >= COMPANY_CONFIDENCE:
        search_company = result_json.get("detected_company", "")

    if result_json.get("person_confidence", 0) >= PERSON_CONFIDENCE:
        search_person = result_json.get("detected_person", "")

    # ----------------------------
    # 1回目：通常検索
    # ----------------------------
    for company, name, department, gender, feature_note in rows:
        matched = False

        if search_company and search_person:
            if company == search_company and name == search_person:
                matched = True

        elif search_company:
            if company == search_company:
                matched = True

        elif search_person:
            if name == search_person:
                matched = True

        else:
            if company in raw_text or name in raw_text:
                matched = True

        if matched:
            results.append({
                "company": company,
                "name": name,
                "department": department,
                "gender": gender,
                "feature_note": feature_note
            })

    # 通常検索で見つかったらそのまま返す
    if results:
        return results

    # ----------------------------
    # 2回目：fallback検索
    # 厳密条件で0件のときだけ少し緩める
    # ----------------------------
    weak_company = ""
    weak_person = ""

    if result_json.get("company_confidence", 0) >= WEAK_COMPANY_CONFIDENCE:
        weak_company = result_json.get("detected_company", "")

    if result_json.get("person_confidence", 0) >= WEAK_PERSON_CONFIDENCE:
        weak_person = result_json.get("detected_person", "")

    # fallbackでは人名を優先
    if weak_person:
        for company, name, department, gender, feature_note in rows:
            if name == weak_person:
                results.append({
                    "company": company,
                    "name": name,
                    "department": department,
                    "gender": gender,
                    "feature_note": feature_note
                })

        if results:
            return results

    # 人名がダメなら会社名で候補表示
    if weak_company:
        for company, name, department, gender, feature_note in rows:
            if company == weak_company:
                results.append({
                    "company": company,
                    "name": name,
                    "department": department,
                    "gender": gender,
                    "feature_note": feature_note
                })

        if results:
            return results

    return results


@app.route("/", methods=["GET", "POST"])
def index():
    raw_text = ""
    results = []
    result_json = None

    if request.method == "POST":
        file = request.files.get("audio_file")

        if file:
            raw_text = transcribe_audio(file)

            rows = fetch_contacts()
            company_list, company_people_map = build_company_people_map(rows)

            result_json = judge_with_chatgpt(raw_text, company_list, company_people_map)

            results = filter_contacts(rows, raw_text, result_json)

    return render_template(
        "index.html",
        text=raw_text,
        raw_text=raw_text,
        results=results,
        result_json=result_json   # ←これ追加
    )


if __name__ == "__main__":
    app.run(debug=True)