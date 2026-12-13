"""Sequential public Central Board searches, independent of collection jobs."""
import json
from hashlib import sha256
from email.utils import parsedate_to_datetime
from time import sleep, time

import requests

from setad_scope.collectors.auction_sources.parsers.centralboard import extract_rows, page_totals

URL = "https://gw.setadiran.ir/api/centralboard/cards/"
FILTERS = {
    "searchTypeCode": 0,
    "boardCode": "1,2,3",
    "tagCode": "1431,1432,1435,4121,4130,4128,4120,4123,4134,31,32,33,343,342,341,35",
    "isLogin": "false",
    "userRole": 0,
    "queryText": "",
    "pageSize": 5,
    "sort": "score,desc",
}


class BoardError(Exception):
    pass


class BoardWait(BoardError):
    def __init__(self, response):
        super().__init__(f"دریافت از ستاد موقتاً متوقف شد (خطای {response.status_code}).")
        self.delay = 0
        header = response.headers.get("Retry-After")
        if header:
            try:
                self.delay = max(0, int(header))
            except ValueError:
                try:
                    self.delay = max(0, parsedate_to_datetime(header).timestamp() - time())
                except (ValueError, TypeError, OverflowError, OSError):
                    pass


def fetch_page(session, word, page):
    response = session.get(
        URL, params={**FILTERS, "keyword": word, "pageNumber": page},
        timeout=(8, 30), allow_redirects=False,
    )
    if response.status_code in (428, 429):
        raise BoardWait(response)
    if response.status_code == 403:
        raise BoardError("دسترسی محدود شده است. وضعیت و کد امنیتی را در برد ستاد بررسی کنید.")
    if response.status_code != 200:
        raise BoardError(f"برد ستاد خطای {response.status_code} برگرداند.")
    try:
        payload = response.json()
    except ValueError:
        raise BoardError("پاسخ برد معتبر نیست. احتمال نمایش کد امنیتی وجود دارد.") from None
    if isinstance(payload, dict) and (payload.get("captchaRequired") or payload.get("captcha")):
        raise BoardError("برد ستاد کد امنیتی درخواست کرده است.")
    return payload


def card_identity(card):
    # One auction can have several parties. Zero cart IDs are common on ordinary cards.
    fields = ("boardCode", "tagCode", "tableId", "partyNumber", "reqId", "cartId", "ticketId", "number")
    key = tuple(str(card.get(field) or "") for field in fields)
    if not any(key[2:]):
        raise BoardError("شناسه آگهی در پاسخ برد موجود نیست.")
    return key


def search_keywords(words, report, checkpoint, requests_sent):
    unique = checkpoint["unique"]
    for key, item in unique.items():
        if "id" not in item:
            item["id"] = sha256(key.encode()).hexdigest()
    with requests.Session() as session:
        session.trust_env = False
        session.headers.update({"Accept": "application/json", "Origin": "https://fe.setadiran.ir"})
        for offset in range(checkpoint["completed"], len(words)):
            word = words[offset]
            page = checkpoint["page"]
            pages = checkpoint.get("pages")
            received = checkpoint.get("received", 0)
            seen_pages = checkpoint.get("seen", [])
            while pages is None or page < pages:
                if requests_sent:
                    sleep(1)
                requests_sent += 1
                report(index=offset + 1, word=word, page=page + 1, pages=pages,
                       page_done=page, received=received, expected=checkpoint.get("expected"),
                       requests=requests_sent)
                payload = fetch_page(session, word, page)
                try:
                    rows = extract_rows(payload)
                    count, total = page_totals(payload, FILTERS["pageSize"])
                except (ValueError, RuntimeError):
                    raise BoardError("ساختار پاسخ برد یا تعداد صفحات معتبر نیست.") from None
                if total is None or total < 0 or (not rows and (page or total or count > 1)):
                    raise BoardError("نتایج ناقص دریافت شد. دوباره تلاش کنید.")
                if pages is None:
                    pages = count
                expected = checkpoint.get("expected", total)
                received += len(rows)
                if page + 1 == pages and received < expected:
                    raise BoardError("همه نتایج واژه دریافت نشد. دوباره تلاش کنید.")
                if not all(isinstance(card, dict) for card in rows):
                    raise BoardError("اطلاعات کارت‌های برد معتبر نیست.")
                identities = [json.dumps(card_identity(card)) for card in rows]
                if identities in seen_pages:
                    raise BoardError("برد یک صفحه تکراری برگرداند. دوباره تلاش کنید.")
                for key, card in zip(identities, rows):
                    if key not in unique:
                        display = {name: card.get(name) for name in (
                            "title", "boardName", "boardCode", "categoryName", "tagCode",
                            "needType", "orgName", "provinceName", "cityName", "basePrice",
                            "jalaliDocumentDeadlineDate", "jalaliSendDeadlineDate",
                            "jalaliFromProposalDate", "insertDate", "aucState", "partyNumber",
                        )}
                        display["number"] = str(card.get("number") or "")
                        unique[key] = {"card": display, "keywords": [], "id": sha256(key.encode()).hexdigest()}
                    matches = unique[key]["keywords"]
                    if word not in matches:
                        matches.append(word)
                page += 1
                done = page == pages
                checkpoint.update(
                    completed=offset + int(done), page=0 if done else page,
                    received=0 if done else received, pages=None if done else pages,
                    seen=[] if done else [*seen_pages, identities],
                )
                seen_pages = checkpoint["seen"]
                if done:
                    checkpoint.pop("expected", None)
                else:
                    checkpoint["expected"] = expected
                report(pages=pages, page_done=page, received=received,
                       expected=expected, found=len(unique), completed=checkpoint["completed"],
                       attempts=0)
    return list(unique.values())
