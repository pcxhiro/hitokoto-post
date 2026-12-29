#!/usr/bin/env python3
"""Gemini API（無料枠）で当日の台本を作る＋PDCA。

入力: スプレッドシートの過去ログ（再生数つき）と蓄積された改善ルール
出力: 質問・回答・コメント文の材料・本の検索キーワード・新しい改善ルール
Gemini が失敗した場合は内蔵の予備台本（オリジナル3本）から未使用のものを出す。
"""
import datetime
import json
import os
import time

FALLBACK_SCRIPTS = [
    {
        "question": "同僚の名前を、呼ぶ直前でど忘れしてしまいます。",
        "answer": "名前は、出てこない時ほど近くにいます。まずは目を合わせて微笑む。それだけで、会話のドアは開きます。名前はあとから、そっと追いついてきますよ。",
        "comment_lead": "名前が出てこない瞬間、ありますよね。",
        "new_rule": "",
    },
    {
        "question": "休憩室で一人でいるのを見られるのが、少し恥ずかしいです。",
        "answer": "一人休憩は、孤立ではなく充電です。スマホを置いて窓の外を見る3分は、午後の自分への先行投資ですよ。",
        "comment_lead": "一人で休む時間も、大切な時間です。",
        "new_rule": "",
    },
    {
        "question": "提出した資料の誤字を、送った直後に見つけてしまいました。",
        "answer": "誤字は、送った直後にだけ光って見える不思議な文字です。訂正の一文を添えれば、それは丁寧さの証拠に変わりますよ。",
        "comment_lead": "送った直後の誤字発見、あるあるですね。",
        "new_rule": "",
    },
    {
        "question": "朝、家を出る直前になって、鍵が見当たらなくなります。",
        "answer": "鍵は、慌てるほど隠れる名人です。玄関で一度立ち止まって、昨日の自分の動きをゆっくり再生してみてください。",
        "comment_lead": "出発直前の探し物、焦りますよね。",
        "new_rule": "",
    },
    {
        "question": "会議で意見を求められると、頭が真っ白になります。",
        "answer": "真っ白は、考えていないのではなく、全部が一度に出ようとしている状態です。まずは「一点だけ」と前置きして、一つだけ出してみてください。",
        "comment_lead": "急に振られると、固まってしまいますよね。",
        "new_rule": "",
    },
    {
        "question": "週末に何もしないまま終わると、損した気分になります。",
        "answer": "何もしない週末は、空白ではなく余白です。余白があるから、次の週の文字が読みやすくなりますよ。",
        "comment_lead": "何もしない休日も、立派な休日です。",
        "new_rule": "",
    },
    {
        "question": "上司の機嫌が悪い日は、自分のせいかと気になります。",
        "answer": "他人の機嫌の天気図まで、あなたの担当ではありません。まずは自分の席の周りだけ、穏やかな晴れにしておきましょう。",
        "comment_lead": "相手の機嫌に振り回される日、ありますよね。",
        "new_rule": "",
    },
    {
        "question": "運動しなければと思いながら、もう何年も経ちました。",
        "answer": "運動は、始める前の年数で競うものではありません。今日は駅の階段を一段だけ多く。体は小さな約束から信じてくれますよ。",
        "comment_lead": "運動の先延ばし、仲間は多いはずです。",
        "new_rule": "",
    },
    {
        "question": "人の相談には乗れるのに、自分の悩みは言えません。",
        "answer": "聞く側の人ほど、自分の席が空きがちです。今日は小さな悩みを一つだけ、信頼できる人に預けてみてください。",
        "comment_lead": "聞き役の人にも、聞いてもらう番があります。",
        "new_rule": "",
    },
    {
        "question": "締め切りが近づくほど、部屋の掃除がしたくなります。",
        "answer": "それは逃避ではなく、脳の準備運動です。5分だけ片づけて、机に戻る。掃除が終わる頃には、着手のハードルも下がっていますよ。",
        "comment_lead": "締め切り前の掃除、つい始めてしまいますよね。",
        "new_rule": "",
    },
    {
        "question": "同世代の活躍を見ると、自分だけ遅れている気がします。",
        "answer": "人生の時刻表は、人ごとに路線が違います。あなたの列車は、あなたの駅に、あなたの時間で着きますよ。",
        "comment_lead": "比べると焦る日も、ありますよね。",
        "new_rule": "",
    },
    {
        "question": "夜、明日の心配でなかなか寝つけません。",
        "answer": "心配は、夜にだけ大きく見える影です。明日の自分へのメモを一行書いて、枕元に置く。あとは布団に引き継ぎましょう。",
        "comment_lead": "寝る前の心配、つい膨らんでしまいますよね。",
        "new_rule": "",
    },
]

PROMPT_TEMPLATE = """あなたは縦型ショート動画シリーズ『15秒のひとことポスト』の構成作家兼アナリストです。
このシリーズは、架空の相談窓口に届いた小さなお悩み（質問カード）に、
丁寧でユーモアのある「神回答」が返ってくる、15〜20秒の動画です。

# これまでの投稿と成績（新しい順ではなく時系列順）
{history}

# これまでに蓄積された改善ルール
{rules}

# あなたの仕事
1. 成績データを眺め、どんな質問・回答が伸びているか傾向を読む（PDCAの分析）。
2. その分析を反映して、今日の新しい台本を1本作る。
3. 傾向から言える改善ルールを1つだけ提案する（既存ルールの繰り返しは禁止。
   データから言えない場合は空文字にする）。

# 台本の制約（必ず守ること）
- 質問: 日常の小さな悩み。読み上げて約5秒（30字程度まで）。過去の質問と重複禁止。
- 回答: 読み上げて約12秒（60〜80字）。丁寧で優しく、クスッと笑える比喩や言い換えを1つ入れる。
- 実在の人物・団体・商品・書籍名は出さない。医療・法律・金銭の断定的アドバイスはしない。
  専門家の相談窓口を名乗らない。誰かを傷つける内容、煽り、誇大表現は禁止。
- 連絡手段を「メール」に偏らせない。今どきの連絡はDMやチャットが中心なので、
  質問・回答に出す連絡手段は場面に合うもの（DM、チャット、メッセージ、電話、
  直接会って話す等）から選び、「メール」は本当に合う場面でのみ使う。
- 場面の種類を前回と重ねない。特に「連絡・通知への不安」（チャット、メール、
  通知、電話など）の場面が続くと目立つので、前回の質問がその種類だった場合は、
  対面の場面や、仕事以外の日常の場面から選ぶこと。
- 相手を落ち着かせる場面では「落ち着いて」と直接言わない（逆効果になるため）。
  代わりに、具体的な小さな身体の行動を1つ提案する。例: 画面から目を離す、
  窓の外を見る、席を立って少し歩く、肩の力を抜いて大きく息を吐く、
  天井を見上げて首を回す、背伸びをする、指先を温める。
  提案する行動は、その場面で実際にできる自然なものに限ること。
  スーパーや駅、エレベーター、会議中など人前・公共の場で目を閉じる、
  その場に立ち止まるなど、不自然・不審に見える行動は禁止。
  場面に合わない落ち着かせ方は、どれほど定番でも使わないこと。
  「いったん温かいお茶を飲んで」の言い回しは使いすぎのため使わない。
  水やお茶を飲む提案（「冷たいお水を一口飲んで」等）も使いすぎのため、
  当面は使わないこと。
  提案する行動は毎回違うものにし、「10秒だけ」「5分だけ」のように短い時間を
  添えたり、「一緒に」の形にしたりすると、押し付けがましくならない。
- comment_lead: 投稿コメントの文。その日の悩みに寄り添う優しい言葉（40字程度）。
  コメントに外部リンクは付けない。

# 出力形式（JSONのみ。前置き・コードフェンス禁止）
{{"question": "...", "answer": "...", "comment_lead": "...",
  "new_rule": "..."}}
"""


def _history_text(log_rows, limit=14):
    rows = [r for r in log_rows if r.get("動画ID")][-limit:]
    if not rows:
        return "（まだ投稿データがありません。1本目の実績: 布団から出られない悩みは鉄板の共感ネタでした）"
    lines = []
    for r in rows:
        lines.append(
            f"- 質問「{r['質問']}」 再生数={r['再生数'] or '未取得'} "
            f"高評価={r['高評価'] or '未取得'} 平均視聴秒={r['平均視聴秒'] or '未取得'}")
    return "\n".join(lines)


def _rules_text(rules):
    if not rules:
        return "（まだルールはありません）"
    return "\n".join(f"- {r}" for r in rules)


# 「連絡・通知への不安」の場面が続くと目立つため、場面の大分類を
# 判定して、前回と同じ種類が連続しないようにする（生成・予備共通）。
_CONTACT_WORDS = ("チャット", "DM", "メール", "通知", "電話", "スマホ",
                  "メンション", "メッセージ", "LINE", "着信")


def _category(question):
    if any(w in question for w in _CONTACT_WORDS):
        return "contact"
    return "other"


def _last_category(log_rows):
    rows = [r for r in log_rows if r.get("質問")]
    if not rows:
        return None
    return _category(rows[-1]["質問"])


def _fallback(log_rows):
    used = {r.get("質問", "") for r in log_rows}
    # 開始位置を日付でずらす。ログが読めなかった日でも、毎回同じ
    # 予備台本（先頭の1本）に寄って重複投稿になるのを防ぐため。
    start = datetime.date.today().toordinal() % len(FALLBACK_SCRIPTS)
    ordered = FALLBACK_SCRIPTS[start:] + FALLBACK_SCRIPTS[:start]
    unused = [s for s in ordered if s["question"] not in used]
    # 前回が「連絡・通知」場面なら、まずは別の種類の予備台本を優先する
    if _last_category(log_rows) == "contact":
        for s in unused:
            if _category(s["question"]) != "contact":
                return dict(s)
    if unused:
        if len(unused) <= 3:
            print(f"[script] WARNING: fallback scripts left: {len(unused)}")
        return dict(unused[0])
    raise RuntimeError(
        "fallback scripts exhausted; skipping post to avoid a duplicate")


def generate(log_rows, rules):
    """台本 dict を返す。使用経路も print する。"""
    api_key = os.environ.get("GEMINI_API_KEY", "")
    model = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.8-flash"
    if not api_key:
        print("[script] GEMINI_API_KEY not set; using fallback script")
        return _fallback(log_rows)
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key)
        last_cat = _last_category(log_rows)
        avoid_note = ""
        data = None
        for regen in range(3):
            prompt = PROMPT_TEMPLATE.format(
                history=_history_text(log_rows), rules=_rules_text(rules))
            prompt += avoid_note
            res = None
            last_err = None
            # 503（混雑）など一時的な失敗に備えて最大3回まで再試行する
            for attempt in range(3):
                try:
                    res = client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=1.0),
                    )
                    break
                except Exception as e:
                    last_err = e
                    print(f"[script] Gemini attempt {attempt + 1} failed ({e})")
                    if attempt < 2:
                        time.sleep(20 * (attempt + 1))
            if res is None:
                raise RuntimeError(f"Gemini failed after retries: {last_err}")
            candidate = json.loads(res.text)
            for key in ("question", "answer", "comment_lead"):
                if not str(candidate.get(key, "")).strip():
                    raise ValueError(f"missing field: {key}")
            candidate.setdefault("new_rule", "")
            # 前回も「連絡・通知」場面だと連続して目立つので作り直す。
            # 3回とも重なったら、別の種類の予備台本に切り替える。
            if (last_cat == "contact"
                    and _category(candidate["question"]) == "contact"):
                if regen < 2:
                    print("[script] contact-scene streak; regenerating")
                    avoid_note = (
                        "\n\n# 追加の指示（必ず守ること）\n"
                        "前回の質問も「連絡・通知への不安」の場面でした。"
                        "同じ種類の場面が続くと目立つので、今回はチャット・"
                        "メール・通知・電話などの連絡場面は使わず、対面の"
                        "場面か、仕事以外の日常の場面で小さな悩みを作って"
                        "ください。")
                    continue
                print("[script] contact-scene streak persists; using fallback")
                return _fallback(log_rows)
            data = candidate
            break
        if data is None:
            return _fallback(log_rows)
        print(f"[script] generated by Gemini ({model})")
        return data
    except Exception as e:
        print(f"[script] Gemini failed ({e}); using fallback script")
        return _fallback(log_rows)
