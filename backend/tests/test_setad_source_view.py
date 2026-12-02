from __future__ import annotations

from app.services import setad_source_view


def test_fetch_notice_view_bootstraps_session_and_uses_page_conversation(monkeypatch):
    class FakeResponse:
        def __init__(self, text, url="https://eauc.setadiran.ir/eauc/welcome.action?gateway=setad"):
            self.text = text
            self.url = url

        def raise_for_status(self):
            return None

    class FakeSession:
        def __init__(self):
            self.trust_env = True
            self.calls = []

        def get(self, url, **kwargs):
            self.calls.append(("get", url, kwargs))
            return FakeResponse(
                '<input type="hidden" name="mainAction_conversation" value="17">'
                '<link rel="stylesheet" href="/eauc/themes/start/styles/components.min.css">'
            )

        def post(self, url, **kwargs):
            self.calls.append(("post", url, kwargs))
            return FakeResponse(
                '<form id="auctionDetailsViewAction-loadFormPart">'
                '<input type="hidden" name="auctionDto.auction.id" value="545030">'
                '<p>جزئیات آگهی</p><script>alert(1)</script></form>'
            )

    session = FakeSession()
    monkeypatch.setattr(setad_source_view.requests, "Session", lambda: session)

    page = setad_source_view.fetch_notice_view("545030")

    assert session.trust_env is False
    assert session.calls[0][0] == "get"
    method, url, kwargs = session.calls[1]
    assert method == "post"
    assert url.endswith(setad_source_view.DETAIL_PATH)
    assert kwargs["params"] == {"mainAction_conversation": "17"}
    assert kwargs["data"] == {
        "auctionId": "545030",
        "backActionName": "welcome-home-formPart",
    }
    assert "جزئیات آگهی" in page
    assert "alert(1)" not in page
    assert "components.min.css" in page




def test_unavailable_notice_marks_saved_data_and_escapes_values():
    page = setad_source_view.render_unavailable_notice("<script>alert(1)</script>", "123", "سازمان", None, "خطا")
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert "نه پاسخ زنده" in page
    assert "123" in page
