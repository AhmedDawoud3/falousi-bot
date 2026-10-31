"""Telegram reply templates (SPEC section 7). Plain text, never parse_mode."""

from falousi.money import fmt

HELP = "ابعت فويس أو اكتب المصروف، مثلاً: «قهوة بخمسين».\nأو اسأل: «فاضل كام».\n/month /last /undo /budget /export /web"
SAVED_ONE = "تمام. {what}.\nفاضل {remaining} ج من {budget} ج."
SAVED_MANY = "سجلت {n}:\n{lines}\nفاضل {remaining} ج من {budget} ج."
SAVED_FIXED = "(ثابت، مش من الرقم الحر)"
SAVED_GOAL = "تمام. {what} من فلوس «{goal}»."
SAVED_INCOME = "تمام. دخل {amount} ج."
SAVED_TRANSFER = "تمام. حولت {amount} ج لـ «{account}»."
SAVED_PREVIOUS_MONTH = "(اتسجل على الشهر اللي فات.)"
SAVED_TRADE = "تمام. {side} {quantity} {ticker} بـ {price} ج."
ASK_ONE = "سمعت {what}. صح؟ قول «أيوه» أو ابعت المبلغ الصح."
ASK_MANY = "سمعت {n}:\n{lines}\nصح؟ قول «أيوه» أو «لأ»."
ASK_TRADE = "سمعت: {side} {quantity} {ticker} بـ {price} ج. صح؟ قول «أيوه» أو «لأ»."
CANCELLED = "لغيت: {what}."
REMINDER = "لسه مستني تأكيد {what}."
EXPIRED = "ماسجلتش {what}: عدّت 10 دقايق من غير تأكيد."
NO_AMOUNT = "مسمعتش المبلغ. قول تاني، مثلاً: «قهوة بخمسين»."
CORRECTED = "عدّلت لـ {what}. فاضل {remaining} ج."
UNDONE = "مسحت: {what}."
NOTHING_TO_UNDO = "مفيش حاجة أمسحها."
NOTHING_TO_CORRECT = "مفيش حاجة أعدّلها."
MONTH = "الشهر ده: صرفت {used} ج من {budget} ج. فاضل {remaining} ج. ({count} عملية)"
LAST = "آخر {n}:\n{lines}"
LAST_EMPTY = "مفيش مصاريف لسه."
BALANCE_GAP = "المفروض معاك {expected} ج، وإنت قلت {stated} ج. يعني {gap} ج مش متسجلين. أسجلهم؟ قول «أيوه» أو «لأ»."
BALANCE_SURPLUS = "المفروض معاك {expected} ج، وإنت قلت {stated} ج. يعني {gap} ج زيادة. أسجلهم دخل؟ قول «أيوه» أو «لأ»."
BALANCE_SAVED = "تمام. {gap} ج «مش متسجل». فاضل {remaining} ج من {budget} ج."
BALANCE_MATCHES = "مظبوط. معاك {stated} ج."
ALERT_80 = "صرفت 80% من الرقم الحر وفاضل {days_left} يوم في الشهر."
ALERT_100 = "الرقم الحر خلص. وقّف المصاريف الحرة لحد آخر الشهر."
ALERT_NEGATIVE = "الرقم الحر خلص وبقى بالسالب {abs_remaining} ج. وقّف المصاريف الحرة لحد آخر الشهر."
CATEGORY_LIMIT = "عدّيت حد «{category}»: صرفت {used} ج من {limit} ج."
BUDGET_SET = "الرقم الحر الشهري بقى {budget} ج."
BUDGET_INVALID = "اكتبها كده: /budget 8000"
EXPORT_INVALID = "اكتبها كده: /export all أو /export 2026-10"
EXPORT_EMPTY = "مفيش مصاريف في الفترة دي."
VOICE_TOO_LONG = "الرسالة الصوتية طويلة. خليها أقل من {n} ثانية."
DAILY_LIMIT = "وصلت الحد اليومي للرسايل الصوتية. اكتب المصروف."
FAILURE = "حصلت مشكلة وأنا بسمع. جرّب تاني أو اكتب المبلغ."

SIDES = {"buy": "شراء", "sell": "بيع"}
UNLOGGED_NOTE = "مش متسجل"
SURPLUS_NOTE = "زيادة"


def what(amount_pt, note):
    return f"{fmt(amount_pt)} ج على «{note}»" if note else f"{fmt(amount_pt)} ج"


def item_line(amount_pt, note):
    return f"• {fmt(amount_pt)} ج: {note}" if note else f"• {fmt(amount_pt)} ج"


def last_line(date, amount_pt, note):
    return f"{date}: {fmt(amount_pt)} ج: {note}" if note else f"{date}: {fmt(amount_pt)} ج"


def join(*parts):
    return "\n".join(part for part in parts if part)
