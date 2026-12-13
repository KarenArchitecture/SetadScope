"""Sequential public Central Board searches, independent of collection jobs."""
from time import sleep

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


def fetch_page(session, word, page):
    response = session.get(
        URL, params={**FILTERS, "keyword": word, "pageNumber": page},
        timeout=(8, 30), allow_redirects=False,
    )
    if response.status_code in (403, 429):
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


def search_keywords(words, report):
    unique = {}
    requests_sent = 0
    with requests.Session() as session:
        session.trust_env = False
        session.headers.update({"Accept": "application/json", "Origin": "https://fe.setadiran.ir"})
        for index, word in enumerate(words, 1):
            page = 0
            pages = None
            received = 0
            seen_pages = set()
            while pages is None or page < pages:
                if requests_sent:
                    sleep(1)
                requests_sent += 1
                report(index=index, word=word, page=page + 1, pages=pages, requests=requests_sent)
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
                    expected = total
                received += len(rows)
                if page + 1 == pages and received < expected:
                    raise BoardError("همه نتایج واژه دریافت نشد. دوباره تلاش کنید.")
                if not all(isinstance(card, dict) for card in rows):
                    raise BoardError("اطلاعات کارت‌های برد معتبر نیست.")
                identities = tuple(card_identity(card) for card in rows)
                if identities in seen_pages:
                    raise BoardError("برد یک صفحه تکراری برگرداند. دوباره تلاش کنید.")
                seen_pages.add(identities)
                for key, card in zip(identities, rows):
                    if key not in unique:
                        display = {name: card.get(name) for name in (
                            "title", "boardName", "boardCode", "categoryName", "tagCode",
                            "needType", "orgName", "provinceName", "cityName", "basePrice",
                            "jalaliDocumentDeadlineDate", "jalaliSendDeadlineDate",
                        )}
                        display["number"] = str(card.get("number") or "")
                        unique[key] = {"card": display, "keywords": []}
                    matches = unique[key]["keywords"]
                    if word not in matches:
                        matches.append(word)
                page += 1
                report(pages=pages, found=len(unique), completed=index if page == pages else index - 1)
    return list(unique.values())
