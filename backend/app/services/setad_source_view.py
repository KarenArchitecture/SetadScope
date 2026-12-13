from __future__ import annotations

import html
import logging
import re
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit

import requests


EAUC_ORIGIN = "https://eauc.setadiran.ir"
EAUC_LANDING_URL = f"{EAUC_ORIGIN}/eauc/welcome.action?gateway=setad"
# The auction-number formatters in Setad's public welcome page use a
# different action for each grid. The item-number formatters are separate.
DETAIL_PATHS = {
    "movable": "/eauc/auctionDetailsViewAction-loadFormPart.action",
    "immovable": "/eauc/immovableAuctionDetail-loadFormPart.action",
    "rental": "/eauc/rentalAuctionDetails-load-formPart.action",
    "minor": "/eauc/minorAuctionDetails-load-formPart.action",
}


CLEARANCE_SOURCES = {
    "executive_agencies": "setad_clearance_executive_agencies",
    "amval_tamliki": "setad_clearance_amval_tamliki",
}
EAUC_SOURCES = {"setad_main_estate", "setad_immovable", "setad_rental", "setad_minor"}


def auction_detail_link(request, record_id, group, source, category, auction_id, reference):
    """Prefer a public URL. EAUC details require SetadScope's session-backed view."""
    if category == "clearance":
        if not source or source != CLEARANCE_SOURCES.get(group):
            return None
        try:
            return build_centralboard_detail_url(reference)
        except SetadSourceError:
            return None
    if group == "executive_agencies" and source in EAUC_SOURCES and auction_id:
        url = request.url_for("get_auction_source_view", auction_id=record_id)
        return str(url.include_query_params(notice=auction_id))
    return None


class SetadSourceError(RuntimeError):
    pass


def build_centralboard_detail_url(base_trade_id: object) -> str:
    """Build the public Central Board detail URL from its partyNumber/baseTradeId."""
    identifier = str(base_trade_id or "").strip()
    if not re.fullmatch(r"\d{1,40}", identifier):
        raise SetadSourceError("شناسه معامله برای ساخت لینک مستقیم معتبر نیست.")

    query = urlencode({
        "appType": "955",
        "tradeType": "1063",
        "baseTradeId": identifier,
        "comeFromApp": "board",
        "page": "tradeDetail",
    })
    return (
        "https://fe.setadiran.ir/setadproposal/public?"
        + query
        + "#/baseTradeDetail-0"
    )


class _LandingMetadata(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.conversation: str | None = None
        self.stylesheets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): value for key, value in attrs}
        if tag.lower() == "input" and values.get("name") == "mainAction_conversation":
            self.conversation = values.get("value")
        if tag.lower() == "link" and "stylesheet" in (values.get("rel") or "").lower():
            href = values.get("href")
            if href:
                absolute = urljoin(EAUC_LANDING_URL, href)
                parsed = urlsplit(absolute)
                if parsed.scheme == "https" and parsed.netloc == "eauc.setadiran.ir":
                    self.stylesheets.append(absolute)


class _FragmentSanitizer(HTMLParser):
    """Keep the server-rendered notice markup, while removing executable content."""

    ALLOWED_TAGS = {
        "a", "b", "blockquote", "br", "button", "caption", "center", "div", "em",
        "fieldset", "font", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i",
        "img", "input", "label", "legend", "li", "ol", "option", "p", "pre",
        "select", "small", "span", "strong", "sub", "sup", "table", "tbody", "td",
        "textarea", "tfoot", "th", "thead", "tr", "u", "ul",
    }
    VOID_TAGS = {"br", "hr", "img", "input"}
    DROP_CONTENT_TAGS = {"script", "iframe", "object", "embed", "applet"}
    ALLOWED_ATTRS = {
        "align", "alt", "aria-label", "border", "cellpadding", "cellspacing", "checked",
        "class", "colspan", "dir", "disabled", "for", "height", "id", "name", "readonly",
        "role", "rowspan", "selected", "src", "style", "title", "type", "value", "width",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.form_actions: set[str] = set()
        self._drop_depth = 0
        self._replaced_forms = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self._drop_depth:
            if tag in self.DROP_CONTENT_TAGS:
                self._drop_depth += 1
            return
        if tag in self.DROP_CONTENT_TAGS:
            self._drop_depth = 1
            return
        if tag == "form":
            for key, value in attrs:
                if key.lower() in {"id", "name", "action"} and value:
                    self.form_actions.add(value.removeprefix("/eauc/").partition(".")[0])
            tag = "div"
            self._replaced_forms += 1
        if tag not in self.ALLOWED_TAGS:
            return

        safe_attrs: list[str] = []
        attr_values = {key.lower(): value for key, value in attrs}
        input_type = (attr_values.get("type") or "").lower()
        for key, value in attrs:
            key = key.lower()
            if key not in self.ALLOWED_ATTRS or key.startswith("on") or value is None:
                continue
            if key == "src":
                absolute = urljoin(EAUC_LANDING_URL, value)
                parsed = urlsplit(absolute)
                if parsed.scheme != "https" or parsed.netloc != "eauc.setadiran.ir":
                    continue
                value = absolute
            if key == "style" and re.search(r"expression\s*\(|javascript\s*:", value, re.I):
                continue
            safe_attrs.append(f' {key}="{html.escape(value, quote=True)}"')

        if tag == "input" and input_type in {"text", "password", "hidden"}:
            safe_attrs.append(" readonly=\"readonly\"")
        if tag in {"button", "select"} or (tag == "input" and input_type in {"submit", "button", "checkbox", "radio"}):
            safe_attrs.append(" disabled=\"disabled\"")
        self.parts.append(f"<{tag}{''.join(safe_attrs)}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() not in self.VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._drop_depth:
            if tag in self.DROP_CONTENT_TAGS:
                self._drop_depth -= 1
            return
        if tag == "form" and self._replaced_forms:
            tag = "div"
            self._replaced_forms -= 1
        if tag in self.ALLOWED_TAGS and tag not in self.VOID_TAGS:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self._drop_depth:
            self.parts.append(html.escape(data))

    def handle_entityref(self, name: str) -> None:
        if not self._drop_depth:
            self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if not self._drop_depth:
            self.parts.append(f"&#{name};")


def fetch_notice_view(auction_id: str, category: str) -> str:
    """Replay Setad's welcome-page session bootstrap and its notice-detail POST."""
    detail_path = DETAIL_PATHS.get(category)
    if detail_path is None:
        raise SetadSourceError("مسیر جزئیات این دسته در سامانه ستاد پشتیبانی نمی‌شود.")

    session = requests.Session()
    session.trust_env = False
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    try:
        landing = session.get(EAUC_LANDING_URL, headers=headers, timeout=(10, 30))
        landing.raise_for_status()
        metadata = _LandingMetadata()
        metadata.feed(landing.text)
        if not metadata.conversation:
            raise SetadSourceError("شناسه نشست صفحه از سامانه ستاد دریافت نشد.")

        response = session.post(
            f"{EAUC_ORIGIN}{detail_path}",
            params={"mainAction_conversation": metadata.conversation},
            data={"auctionId": auction_id, "backActionName": "welcome-home-formPart"},
            headers={
                **headers,
                "Accept": "*/*",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Origin": EAUC_ORIGIN,
                "Referer": landing.url,
                "X-Requested-With": "XMLHttpRequest",
            },
            timeout=(10, 30),
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise SetadSourceError("ارتباط با سامانه ستاد برای دریافت جزئیات آگهی برقرار نشد.") from exc
    finally:
        session.close()

    fragment = response.text
    detail_action = detail_path.rsplit("/", 1)[1].split("-", 1)[0]
    sanitizer = _FragmentSanitizer()
    sanitizer.feed(fragment)
    has_detail_marker = any(
        action.partition("-")[0] == detail_action for action in sanitizer.form_actions
    )
    has_error = any(message in fragment for message in (
        "خطا در انجام عملیات مورد نظر",
        "خطا را به مدیر سیستم یا پرسنل پشتیبانی فنی گزارش دهید",
    ))
    if not has_detail_marker or has_error:
        # Record only diagnostic metadata; never log cookies, session IDs or raw HTML.
        logging.getLogger(__name__).warning(
            "Setad detail response rejected: auction_id=%s category=%s http_status=%s detail_marker=%s error_marker=%s body_length=%s",
            auction_id, category, response.status_code, has_detail_marker, has_error, len(fragment),
        )
        raise SetadSourceError("سامانه ستاد جزئیات این آگهی را در نشست فعلی نپذیرفت.")

    stylesheet_tags = "\n".join(
        f'<link rel="stylesheet" href="{html.escape(href, quote=True)}">'
        for href in dict.fromkeys(metadata.stylesheets)
    )
    return f"""<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="{EAUC_ORIGIN}/eauc/">
<title>جزئیات آگهی در سامانه ستاد</title>
{stylesheet_tags}
<style>body {{ margin: 12px; background: #fff; color: #111; }} form {{ margin: 0; }}</style>
</head>
<body>{''.join(sanitizer.parts)}</body>
</html>"""



def render_unavailable_notice(title, notice_number, organization, description, reason):
    """Clearly distinguish saved data from a failed live source request."""
    def safe(value):
        return html.escape(str(value or "—"), quote=True)

    return f"""<!doctype html>
<html lang="fa" dir="rtl">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>جزئیات آگهی - SetadScope</title>
<style>
body {{ font: 15px/1.9 Tahoma, sans-serif; margin: 0; color: #222; background: #f5f5f5; }}
main {{ max-width: 740px; margin: 32px auto; padding: 24px; background: white; border: 1px solid #ddd; border-radius: 12px; }}
aside {{ padding: 12px; border: 1px solid #d6b27c; border-radius: 8px; background: #fff8ec; }}
dt {{ font-weight: bold; }} dd {{ margin: 0 0 12px; overflow-wrap: anywhere; white-space: pre-wrap; }}
a {{ color: #164d85; }}
</style></head>
<body><main><h1>جزئیات آگهی در دسترس نیست</h1>
<aside>{safe(reason)}<br>اطلاعات زیر از دیتابیس SetadScope است، نه پاسخ زنده سامانه ستاد.</aside>
<dl><dt>عنوان</dt><dd>{safe(title)}</dd><dt>شماره آگهی</dt><dd>{safe(notice_number)}</dd>
<dt>سازمان</dt><dd>{safe(organization)}</dd><dt>شرح ذخیره‌شده</dt><dd>{safe(description)}</dd></dl>
<p>برای مشاهده در منبع، شماره آگهی بالا را در سامانه مزایده ستاد جست‌وجو کنید.</p>
<a href="{EAUC_LANDING_URL}" rel="noreferrer">ورود به سامانه مزایده ستاد (صفحه عمومی)</a>
</main></body></html>"""
