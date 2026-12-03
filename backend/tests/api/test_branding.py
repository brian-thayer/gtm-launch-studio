"""The open branding routes (ADR-0008): the app's theme from the loaded catalog, files served by slot."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from gtm_studio.api.app import create_app
from gtm_studio.catalog.source import check_catalog
from gtm_studio.settings import Settings

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
VISUAL = """\
colors: { primary: "#112233", accent: "#445566", peach: "#F0A080" }
fonts: { heading: "Montserrat, sans-serif", body: Roboto }
logo: brand/assets/logo.svg
ui:
  gradient: [primary, peach]
  icons:
    documents: brand/assets/icons/doc.svg
    error: brand/assets/icons/alert.png
"""


@pytest.fixture
def branded_dir(catalog_min_copy: Path) -> Path:
    icons = catalog_min_copy / "brand" / "assets" / "icons"
    icons.mkdir(parents=True)
    (catalog_min_copy / "brand" / "assets" / "logo.svg").write_bytes(SVG)
    (icons / "doc.svg").write_bytes(SVG)
    (icons / "alert.png").write_bytes(PNG)
    (catalog_min_copy / "brand" / "visual.yaml").write_text(VISUAL, encoding="utf-8")
    return catalog_min_copy


@pytest.fixture
def branded(settings: Settings, branded_dir: Path, migrated_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(settings.model_copy(update={"catalog_dir": branded_dir}))) as client:
        yield client


def test_branding_needs_no_login_and_resolves_the_catalog(branded: TestClient) -> None:
    body = branded.get("/api/branding").json()
    version = branded.get("/api/health").json()["catalog_version"]
    assert body == {
        "colors": {"primary": "#112233", "accent": "#445566", "peach": "#F0A080"},
        "gradient": ["#112233", "#F0A080"],
        "fonts": {"heading": "Montserrat, sans-serif", "body": "Roboto"},
        "logo_url": f"/api/branding/logo?v={version}",
        "icons": {
            "documents": f"/api/branding/icons/documents?v={version}",
            "error": f"/api/branding/icons/error?v={version}",
        },
    }


def test_catalog_min_has_colours_but_no_images(client: TestClient) -> None:
    body = client.get("/api/branding").json()
    assert body["colors"] == {"primary": "#112233", "accent": "#445566"}
    assert (body["gradient"], body["logo_url"], body["icons"]) == ([], None, {})
    assert client.get("/api/branding/logo").status_code == 404


def test_no_catalog_is_an_empty_theme_not_a_404(no_catalog_settings: Settings) -> None:
    with TestClient(create_app(no_catalog_settings)) as client:
        response = client.get("/api/branding")
        assert response.status_code == 200
        assert response.json() == {"colors": {}, "gradient": [], "fonts": {}, "logo_url": None, "icons": {}}
        assert client.get("/api/branding/icons/documents").status_code == 404


def test_files_are_served_with_their_type_and_a_sandbox(branded: TestClient) -> None:
    logo = branded.get("/api/branding/logo")
    assert logo.status_code == 200 and logo.content == SVG
    assert logo.headers["content-type"] == "image/svg+xml"
    assert logo.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in logo.headers["content-security-policy"]
    assert "default-src 'none'" in logo.headers["content-security-policy"]
    png = branded.get("/api/branding/icons/error")
    assert (png.headers["content-type"], png.content) == ("image/png", PNG)


@pytest.mark.parametrize(
    "path",
    [
        "/api/branding/icons/unknown",
        "/api/branding/icons/..%2F..%2Fvisual.yaml",
        "/api/branding/icons/Documents",
        "/api/branding/icons/brand%2Fvisual.yaml",
    ],
)
def test_only_mapped_slots_are_served(branded: TestClient, path: str) -> None:
    assert branded.get(path).status_code in (404, 422)


def test_a_file_removed_after_loading_is_a_404(branded: TestClient, branded_dir: Path) -> None:
    (branded_dir / "brand" / "assets" / "icons" / "doc.svg").unlink()
    assert branded.get("/api/branding/icons/documents").status_code == 404


def test_a_missing_file_is_a_catalog_error(branded_dir: Path) -> None:
    (branded_dir / "brand" / "assets" / "logo.svg").unlink()
    _, issues = check_catalog(branded_dir)
    assert [(i.level, i.where) for i in issues] == [("error", "brand/visual.yaml: logo")]
    assert "file not found" in issues[0].message
