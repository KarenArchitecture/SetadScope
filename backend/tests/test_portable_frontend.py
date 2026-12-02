from fastapi.testclient import TestClient

from app import main


def test_portable_frontend_serves_assets_and_react_routes(monkeypatch, tmp_path):
    frontend = tmp_path / "frontend_dist"
    assets = frontend / "assets"
    assets.mkdir(parents=True)
    (frontend / "index.html").write_text(
        "<!doctype html><html><body>SetadScope portable</body></html>",
        encoding="utf-8",
    )
    (assets / "app.js").write_text("console.log('portable');", encoding="utf-8")
    monkeypatch.setattr(main, "FRONTEND_DIR", frontend)

    with TestClient(main.app) as client:
        root = client.get("/")
        route = client.get("/auctions")
        asset = client.get("/assets/app.js")

        assert root.status_code == 200
        assert "SetadScope portable" in root.text
        assert route.status_code == 200
        assert "SetadScope portable" in route.text
        assert asset.status_code == 200
        assert "console.log" in asset.text
        assert client.get("/api/unknown-portable-endpoint").status_code == 404
