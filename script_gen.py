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
        "question": "会社の飲み会、正直行きたくありません。うまく断れますか？",
        "answer": "大丈夫です。「行けたら行きます」は、日本語における丁寧な不参加の表明として古くから親しまれています。今日は心置きなく、家でゆっくり休んでください。",
        "comment_lead": "飲み会の断り方に悩む夜、ありませんか。今日もおつかれさまです。",
        "new_rule": "",
    },
    {
        "question": "月曜の朝、メールを開くのが怖いです。",
        "answer": "メールは開けた瞬間に現実になりますが、開ける前はまだ可能性のままです。まず深呼吸を3回。それから1通だけ、優しそうな件名のものから開いてみてください。",
        "comment_lead": "月曜の朝の inbox は、だれにとっても少し怖いものです。",
        "new_rule": "",
    },
    {
        "question": "買ったまま読んでいない本が5冊あります。",
        "answer": "積読は読書の前段階ではなく、すでに立派な趣味のひとつです。本棚の5冊は、未来のあなたへの贈り物として静かに待機中です。焦らず、今日は1ページからどうぞ。",
        "comment_lead": "積読仲間のみなさん、今日も本棚が充実していますね。",
        "new_rule": "",
    },
    {
        "question": "エレベーターで上司と二人きりになると、気まずくて耐えられません。",
        "answer": "大丈夫です。あの沈黙は、エレベーターが二人分の緊張も一緒に運んでくれている時間です。行き先表示の数字を数えていれば、もう降りる合図はすぐそこです。",
        "comment_lead": "エレベーターの数秒、長く感じますよね。今日もおつかれさまです。",
        "new_rule": "",
    },
    {
        "question": "休みの日なのに、目覚ましより先に目が覚めてしまいます。",
        "answer": "それは、平日の自分が置いていった習慣の目覚ましです。今日は二度寝という名の休暇届を出して、あと10分だけ、自分に甘い朝をどうぞ。",
        "comment_lead": "休みの日の早起き、少しだけ悔しいですよね。",
        "new_rule": "",
    },
    {
        "question": "会議のあと、自分の発言を思い出して一人で反省会が始まります。",
        "answer": "その反省会、議事録に残っているのはあなただけです。他の人はもう、次の会議の心配をしています。10秒だけ目を閉じて、今日の会議は閉会にしましょう。",
        "comment_lead": "一人反省会、つい開いてしまいますよね。",
        "new_rule": "",
    },
    {
        "question": "返信しなければと思いながら、チャットを開けないまま夕方になりました。",
        "answer": "大丈夫です。返信は、速さより届くことが仕事です。まずは画面から目を離して大きく息を吐く。短い一文からで構いません、今日の自分にできる分だけ返しましょう。",
        "comment_lead": "開けないまま夕方、という日もありますよね。",
        "new_rule": "",
    },
    {
        "question": "ランチの雑談で話題が尽き、気まずい沈黙が怖いです。",
        "answer": "沈黙は会話の失敗ではなく、言葉の充電タイムです。まずは3秒だけコップの水を一口飲んでみてください。美味しいものを味わう顔は、どんな話題よりも場を和ませますよ。",
        "comment_lead": "無理に喋ろうとしなくて大丈夫。隣で同じ空気を吸っているだけでも十分素敵です。",
        "new_rule": "",
    },
    {
        "question": "後輩から長文の相談メッセージが届き、どう返すべきか悩みます。",
        "answer": "立派な論文を返す必要はありません。相手の悩みを受け止める「クッション」になれば十分です。まずは肩を一度すくめてストンと落とし、「教えてくれてありがとう」と送りましょう。",
        "comment_lead": "誠実に悩むのは、あなたが優しい証拠。まずは受け止めた一言だけでも十分伝わります。",
        "new_rule": "",
    },
    {
        "question": "電話の最後、噛んで変な挨拶をしてしまい穴に入りたいです。",
        "answer": "それはきっと、あなたの心が相手より少しだけ先に走った証拠です。まずは手のひらをギュッと握ってパッと開きましょう。人間らしい愛嬌は、どんな敬語より記憶に残りますよ。",
        "comment_lead": "受話器を置いた瞬間から、相手はもう次の用事を考えています。どうかご自分を許してね。",
        "new_rule": "",
    },
    {
        "question": "午後になると急に集中力が切れ、画面を眺めるだけになります。",
        "answer": "脳が「そろそろ給油の時間です」とランプを点滅させています。まずは椅子に座ったまま、つま先を10秒だけ天井に向けて伸ばしましょう。血流が戻れば、思考もまた歩き出します。",
        "comment_lead": "一日中全力疾走できる人はいません。午後の小さな休憩は、夕方まで走るための大切な投資です。",
        "new_rule": "",
    },
    {
        "question": "家に帰っても仕事のことが頭から離れず、気持ちが切り替わりません。",
        "answer": "心だけがまだ職場に残業している状態ですね。まずは洗面所で、冷たい水で手を15秒だけ洗ってみてください。物理的に「今日の仕事」を洗い流すと、お部屋の空気も変わりますよ。",
        "comment_lead": "今日一日を乗り切っただけで100点満点です。今夜はもう、自分のためだけに時間を使ってね。",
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
  10秒だけ目を閉じる、窓の外を見る、席を立って少し歩く、肩の力を抜いて大きく
  息を吐く、天井を見上げて首を回す、背伸びをする、指先を温める。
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
        return dict(unused[0])
    return dict(ordered[0])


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
