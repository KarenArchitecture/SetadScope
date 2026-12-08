from __future__ import annotations

import pytest

from app.services import setad_source_view


@pytest.fixture
def session(monkeypatch):
    """Keep only the public request structure from the HAR in this fixture."""
    class FakeResponse:
        def __init__(self, text, url="https://eauc.setadiran.ir/eauc/welcome.action?gateway=setad"):
            self.text = text
            self.url = url
            self.status_code = 200

        def raise_for_status(self):
            return None

    class FakeSession:
        def __init__(self):
            self.trust_env = True
            self.calls = []
            self.fragment = ""
            self.closed = False

        def get(self, url, **kwargs):
            self.calls.append(("get", url, kwargs))
            return FakeResponse(
                '<input type="hidden" name="mainAction_conversation" value="17">'
                '<link rel="stylesheet" href="/eauc/themes/start/styles/components.min.css">'
            )

        def post(self, url, **kwargs):
            self.calls.append(("post", url, kwargs))
            return FakeResponse(self.fragment)

        def close(self):
            self.closed = True

    session = FakeSession()
    monkeypatch.setattr(setad_source_view.requests, "Session", lambda: session)
    return session


@pytest.mark.parametrize(("category", "action", "auction_id"), [
    ("movable", "auctionDetailsViewAction-loadFormPart", "545030"),
    ("immovable", "immovableAuctionDetail-loadFormPart", "123456"),
    ("rental", "rentalAuctionDetails-load-formPart", "539488"),
    ("minor", "minorAuctionDetails-load-formPart", "654321"),
])
def test_fetch_notice_view_uses_category_action_and_landing_conversation(session, category, action, auction_id):
    session.fragment = (
        f'<form action="/eauc/{action}.action">'
        f'<input type="hidden" name="auctionDto.auction.id" value="{auction_id}">'
        '<p>جزئیات آگهی</p><script>alert(1)</script></form>'
    )
    page = setad_source_view.fetch_notice_view(auction_id, category)

    assert session.trust_env is False
    assert session.closed
    assert [method for method, _, _ in session.calls] == ["get", "post"]
    method, url, kwargs = session.calls[1]
    assert method == "post"
    assert url == f"https://eauc.setadiran.ir/eauc/{action}.action"
    assert kwargs["headers"]["Origin"] == "https://eauc.setadiran.ir"
    assert kwargs["headers"]["Referer"] == session.calls[0][1]
    assert kwargs["headers"]["X-Requested-With"] == "XMLHttpRequest"
    assert kwargs["params"] == {"mainAction_conversation": "17"}
    assert kwargs["data"] == {
        "auctionId": auction_id,
        "backActionName": "welcome-home-formPart",
    }
    assert "جزئیات آگهی" in page
    assert "alert(1)" not in page
    assert "components.min.css" in page


@pytest.mark.parametrize("fragment", [
    "<p>لطفاً خطا را به مدیر سیستم یا پرسنل پشتیبانی فنی گزارش دهید.</p>",
    '<script>const url = "/eauc/rentalAuctionDetails-load-formPart.action";</script>',
    '<form id="auctionDetailsViewAction-loadFormPart"><p>آگهی منقول</p></form>',
    '<form id="rentalAuctionDetails-load-formPart"><p>خطا در انجام عملیات مورد نظر</p></form>',
])
def test_fetch_notice_view_rejects_non_detail_html_with_http_200(session, fragment):
    session.fragment = fragment
    with pytest.raises(setad_source_view.SetadSourceError):
        setad_source_view.fetch_notice_view("539488", "rental")


def test_centralboard_detail_url_uses_party_number_as_base_trade_id():
    assert setad_source_view.build_centralboard_detail_url("1406239") == (
        "https://fe.setadiran.ir/setadproposal/public?"
        "appType=955&tradeType=1063&baseTradeId=1406239&comeFromApp=board&page=tradeDetail"
        "#/baseTradeDetail-0"
    )


@pytest.mark.parametrize("invalid_id", [None, "", "1406239/other", "1406239#fragment", "abc"])
def test_centralboard_detail_url_rejects_invalid_trade_ids(invalid_id):
    with pytest.raises(setad_source_view.SetadSourceError):
        setad_source_view.build_centralboard_detail_url(invalid_id)


def test_unavailable_notice_marks_saved_data_and_escapes_values():
    page = setad_source_view.render_unavailable_notice("<script>alert(1)</script>", "123", "سازمان", None, "خطا")
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert "نه پاسخ زنده" in page
    assert "123" in page
