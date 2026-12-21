"""Telegram reply templates (SPEC section 7). Plain text, never parse_mode."""

from __future__ import annotations

from typing import Any

from falousi.domain.money import fmt

HELP = (
    "ابعت فويس أو اكتب المصروف، مثلاً: «قهوة بخمسين».\n"
    "أو اسأل: «فاضل كام».\n"
    "/month /last /undo /budget /people /export"
)
ASK_PEOPLE = "سمعت:\n{lines}\nصح؟ قول «أيوه» أو «لأ»."
SAVED_PEOPLE = "تمام. سجلت:\n{lines}"
LEFT = "فاضل {remaining} ج من {budget} ج."
PEOPLE_LIST = "الفلوس بينك وبين الناس:\n{lines}"
PEOPLE_EMPTY = "مفيش فلوس بينك وبين حد."
AI_CAP = "وقفت تحليل الذكاء الاصطناعي الشهر ده عشان وصل للحد. التسجيل شغال عادي."
ASK_QUEUED = "بشوف وأرد عليك."
UNDO_BUTTON = "رجّع التغيير ده"
UNDO_DONE = "رجّعت {count} تغيير."
UNDO_NOTHING = "مفيش حاجة أرجعها."
DELETE_BUTTON = "امسحها"
KEEP_BUTTON = "سيبها"
ENTRY_DELETED = "مسحتها."
RECEIPT_HINT = "لو حد شاركك فيها قولي مين ودفع كام، وأنا أقسمها."
RECEIPT_ATTACHED = "دي نفس {what} اللي اتسجلت من رسالة البنك، فحطيت تفاصيل الفاتورة عليها."
ASK_FAILED = "معرفتش أجاوب دلوقتي. جرّب تاني بعد شوية."
DAILY_CHANGES = "اللي غيرته النهارده:\n{lines}\nتقدر ترجعه من الوارد والنشاط في الموقع."
AUDIT_ACTIONS = {
    "add": "ضفت",
    "edit": "عدّلت",
    "delete": "مسحت",
    "merge": "دمجت فئات",
    "note": "ملاحظات",
    "split": "قسمت فواتير",
    "followup": "متابعات",
}
BALANCE_GUESS = "ممكن يكون: {guess}."
SCREENSHOT_ASK = "قريت:\n{lines}\nصح؟ قول «أيوه» أو «لأ»."
SCREENSHOT_SAVED = "تمام. سجلت اللي في الصورة."
SCREENSHOT_NOTE = "من صورة"
SCREENSHOT_TOTAL = "الإجمالي"
SMS_IGNORED = "تجاهلتها: مش عملية فلوس."
SMS_SEEN = "الرسالة دي متسجلة قبل كده."
SMS_FROM = "من رسالة البنك:"
SMS_DUPLICATE = (
    "فيه {earlier} متسجلة يوم {date}، وممكن تكون هي نفس العملية دي. "
    "أسجل {what} كمان؟ قول «أيوه» أو «لأ»."
)
SMS_TRANSFER_UNKNOWN = "دي تحويلة بين حساباتك بس معرفتش الحسابين. سجلها من الموقع."
SMS_LOGGED_NOTE = "من رسالة البنك: {what}"
SMS_MATCHED_NOTE = "طابقت مع رسالة البنك: {what}"
SMS_CONFIRM_PROMPT = "رسالة بنك بمبلغ {amount} {currency} عند {merchant}. أسجلها؟"
SMS_MATCH_PROMPT = "رسالة بنك بـ {sms_amt} عند {merchant} — هل هي نفس «{old_note}» ({old_amt})؟"
SMS_REIMBURSE_PROMPT = (
    "تحويلة داخلة {in_amt} من {person} قريبة من مصروف «{exp_note}» ({exp_amt}). "
    "تعويض لبعض (صافي 0)؟"
)
PROPOSAL_YES_BUTTON = "أيوه، نفّذ"
PROPOSAL_NO_BUTTON = "لأ، تجاهل"
PROPOSAL_APPROVED = "تم التنفيذ."
PROPOSAL_REJECTED = "اتجاهل."
PROPOSAL_GONE = "الاقتراح ده اتقفل قبل كده."


def proposal_buttons(proposal_id: str) -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": PROPOSAL_YES_BUTTON, "callback_data": f"prop_yes:{proposal_id}"},
                {"text": PROPOSAL_NO_BUTTON, "callback_data": f"prop_no:{proposal_id}"},
            ]
        ]
    }


EMAIL_REVIEW = "إيميل من ثاندر مش واضح. راجع اللي اتقرا منه."
EMAIL_TRADE = "من ثاندر: {side} {quantity} {ticker} بـ {price} ج."
SPLIT_CONFUSED = "مفهمتش التقسيمة. قولها تاني بالمبالغ وأسماء الناس."
SAVED_ONE = "تمام. {what}.\nفاضل {remaining} ج من {budget} ج."
SAVED_REFUND = "تمام. استرداد {what}.\nفاضل {remaining} ج من {budget} ج."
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
BALANCE_GAP = (
    "المفروض معاك {expected} ج، وإنت قلت {stated} ج. يعني {gap} ج مش متسجلين. "
    "أسجلهم؟ قول «أيوه» أو «لأ»."
)
BALANCE_SURPLUS = (
    "المفروض معاك {expected} ج، وإنت قلت {stated} ج. يعني {gap} ج زيادة. "
    "أسجلهم دخل؟ قول «أيوه» أو «لأ»."
)
BALANCE_SAVED = "تمام. {gap} ج «مش متسجل». فاضل {remaining} ج من {budget} ج."
BALANCE_MATCHES = "مظبوط. معاك {stated} ج."
ALERT_80 = "صرفت 80% من الرقم الحر وفاضل {days_left} يوم في الشهر."
ALERT_100 = "الرقم الحر خلص. وقّف المصاريف الحرة لحد آخر الشهر."
ALERT_NEGATIVE = "الرقم الحر خلص وبقى بالسالب {abs_remaining} ج. وقّف المصاريف الحرة لحد آخر الشهر."
POOL = "من {start}: صرفت {used} ج من {budget} ج. فاضل {remaining} ج. ({count} عملية)"
RUNWAY = "بالمعدل ده يكفّوا حوالي {days} يوم."
UNSPLIT = "فيه دخل لسه متقسمش: {amount} ج. قسّمه من الموقع."
SAVED_BEFORE_POOL = "(قبل ما الرقم الحر يبدأ، فمش محسوب منه.)"
POOL_80 = "صرفت 80% من الرقم الحر من آخر تقسيمة. فاضل {remaining} ج."
POOL_100 = "الرقم الحر خلص. وقّف المصاريف الحرة لحد ما دخل جديد يتقسم."
POOL_NEGATIVE = (
    "الرقم الحر خلص وبقى بالسالب {abs_remaining} ج. وقّف المصاريف الحرة لحد ما دخل جديد يتقسم."
)
SPLIT_PROPOSED = (
    "دخل {amount} ج. اقترحت تقسيمه كده:\n"
    "{lines}\n{reason}\nتقدر تطبقه من الموقع: المساعد أو الوارد."
)
SPLIT_MANUAL = "سجلت دخل {amount} ج، بس معرفتش أقترح تقسيمه دلوقتي. قسّمه من الموقع في المخطط."
SPLIT_BUCKETS = {"free": "حر", "fixed": "ثابت", "invest": "استثمار", "safety": "أمان"}
SPLIT_UNASSIGNED = "مش متقسم"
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


def what(amount_pt: int, note: str) -> str:
    return f"{fmt(amount_pt)} ج على «{note}»" if note else f"{fmt(amount_pt)} ج"


def item_line(amount_pt: int | None, note: str, estimated: bool = False) -> str:
    if amount_pt is None:
        return f"• ؟ ج: {note}" if note else "• ؟ ج"
    prefix = "حوالي " if estimated else ""
    return f"• {prefix}{fmt(amount_pt)} ج: {note}" if note else f"• {prefix}{fmt(amount_pt)} ج"


def last_line(date: str, amount_pt: int, note: str) -> str:
    return f"{date}: {fmt(amount_pt)} ج: {note}" if note else f"{date}: {fmt(amount_pt)} ج"


def people_line(item: dict[str, Any]) -> str:
    """One step of a message that involves other people, shown when asking and saving."""
    amount = fmt(item["amount_pt"])
    if item["kind"] == "to_person":
        return f"• ادّيت {item['person']} {amount} ج"
    if item["kind"] == "from_person":
        return f"• خدت {amount} ج من {item['person']}"
    label = f"{amount} ج: {item['note']}" if item["note"] else f"{amount} ج"
    if item.get("paid_by"):
        return f"• {label} (دفعهم {item['paid_by']}، وعليك ترجعهم)"
    others = item.get("others") or []
    if not others:
        return f"• {label}"
    mine = item["amount_pt"] - sum(other["pt"] for other in others)
    parts = "، ".join(f"{other['person']} {fmt(other['pt'])} ج" for other in others)
    return f"• {label} (نصيبك {fmt(mine)} ج، {parts})"


def balance_line(name: str, pt: int) -> str:
    if pt > 0:
        return f"عند {name} {fmt(pt)} ج ليك."
    if pt < 0:
        return f"عليك {fmt(-pt)} ج لـ {name}."
    return f"خالصين إنت و{name}."


BACKUP_FAILED = "النسخة الاحتياطية بتاعة الأسبوع فشلت ({error}). جرّب /backup"
BACKUP_TOO_LARGE = "النسخة الاحتياطية عدّت ٤٥ ميجا ومحتاجة مراجعة قبل ما تتبعت."
RESTORE_NOT_EMPTY = "الاسترجاع شغال على تطبيق فاضي بس. امسح البيانات الأول من الإعدادات."
RESTORE_INVALID = "ملف النسخة الاحتياطية مش سليم أو متغير فيه."
RESTORE_ASK = "أرجّع النسخة دي؟ ({summary})"
RESTORE_CONFIRM_BUTTON = "أيوه، رجّعها"
RESTORE_CANCEL_BUTTON = "لأ، بلاش"
RESTORE_DONE = "تمام، رجّعت النسخة ({summary})."
RESTORE_CANCELLED = "تمام، مرجّعتش حاجة."
RESTORE_EXPIRED = "تأكيد الاسترجاع انتهى. ابعت الملف تاني لو لسه عايز ترجّعه."
RESTORE_ADMIN_ONLY = "استرجاع النسخة الكاملة متاح للمسؤول بس."
TELEGRAM_LINKED = "تم ربط حسابك في فلوسي بنجاح! ابعت فويس أو اكتب مصروفك دلوقتي."


def backup_summary(counts: dict[str, int]) -> str:
    tx = counts.get("transactions", 0)
    acc = counts.get("accounts", 0)
    other = sum(
        value for table, value in counts.items() if table not in ("transactions", "accounts")
    )
    parts = [f"{tx} عملية", f"{acc} حساب"]
    if other:
        parts.append(f"و{other} سجل تاني")
    return "، ".join(parts)


def join(*parts: str) -> str:
    return "\n".join(part for part in parts if part)


ASK_MERCHANT = "قصدك {first} ولا {second}؟"
ASK_FRIEND = "قصدك {first} ولا {second}؟"
ASK_FRIEND_MANY = "قصدك مين؟\n{choices}"
FRIEND_SPLIT_PROMPT = "«{payer}» سجل {total} ج ({note}) — نصيبك {share} ج. أضيفها على حسابك؟"
FRIEND_REQUEST_PROMPT = (
    "«{name}» (@{handle}) عايز يضيفك في قايمة الأصدقاء على فلوسي عشان تقسموا المصاريف. تقبل؟"
)
FRIEND_REQUEST_APPROVED = "بقيتوا أصدقاء على فلوسي!"
FRIEND_REQUEST_REJECTED = "اترفض طلب الصداقة."
FRIEND_SPLIT_SAVED = "تمام، ضفت نصيبك ({share} ج) على حسابك."
SAVED_MERCHANT = "سجلت {amount} – {merchant}.\nفاضل {remaining} ج من {budget} ج."
SAVED_MERCHANT_ESTIMATED = "سجلت حوالي {amount} – {merchant}.\nفاضل {remaining} ج من {budget} ج."
SAVED_ESTIMATED = "تمام. حوالي {what}.\nفاضل {remaining} ج من {budget} ج."
RECEIPT_MISMATCH = "(ملحوظة: مجموع الأسعار المكتوبة أكبر من الإجمالي المذكور.)"


def memory_applied_line(note: str = "", category: str = "", reason: str = "") -> str:
    """Concise Egyptian Arabic line shown when a saved memory/category rule enriched an entry."""
    parts = [part.strip() for part in (note, category) if part and part.strip()]
    clean_reason = (reason or "").strip()
    if not parts and not clean_reason:
        return ""
    body = " · ".join(parts)
    if body and clean_reason:
        return f"ذكّرتني ({clean_reason}): {body}"
    return f"ذكّرتني: {body or clean_reason}"


def merchant_label(name: str, detail: str = "", note: str = "", spoken: str = "") -> str:
    """Display label for a matched merchant with optional type/category badge and distinct note."""
    base = f"{name} ({detail})" if detail else name
    if note:
        from falousi.domain import merchants

        note_key = merchants.merchant_key(note)
        name_key = merchants.merchant_key(name)
        spoken_key = merchants.merchant_key(spoken) if spoken else ""
        if note_key and note_key not in (name_key, spoken_key):
            return f"{base} – {note}"
    return base
