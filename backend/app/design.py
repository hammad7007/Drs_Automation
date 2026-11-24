"""Visuals: an AI illustration with no text in it, composed with exact text by a browser.

Text, logo and brand colours are laid out in HTML and rendered by Chromium, so
wording is always exact and Urdu is shaped correctly.
"""
import base64
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

from app.config import settings
from app.content import Draft
from app.llm import Usage, generate_image

SIZE = 1080
RTL_LANGUAGES = {"ur"}
RTL_FONT = "Noto Nastaliq Urdu"
# Slide headings per language. Add a language here when adding it to SUPPORTED_LANGUAGES.
HEADINGS = {
    "en": {"takeaways": "Key points", "guidance": "What you can do", "warning": "When to see a doctor"},
    "ur": {"takeaways": "اہم نکات", "guidance": "آپ کیا کر سکتے ہیں", "warning": "ڈاکٹر سے کب رجوع کریں"},
}

_templates = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape(["j2", "html"])
)


@dataclass
class Brand:
    primary_color: str
    secondary_color: str
    accent_color: str
    heading_font: str
    body_font: str
    logo: bytes | None
    doctor_name: str
    clinic: str | None
    disclaimer: str | None


@dataclass
class Slide:
    language: str
    position: int
    image: bytes  # JPEG


def illustrate(title: str, brand: Brand, request: str = "") -> tuple[bytes, Usage]:
    """`request` is what the doctor asked for in the picture, if anything; the fixed rules still apply."""
    prompt = (
        (f"The doctor asked for: {request.strip()[:300]}. " if request.strip() else "") +
        f"A friendly flat vector-style illustration for a health education post titled '{title}'. "
        "Absolutely no text, letters, numbers, labels, logos or watermarks anywhere in the image. "
        "Simple shapes, soft plain background, calm and reassuring, suitable for families in "
        f"{settings.default_market}. Colour palette based on {brand.primary_color} and {brand.accent_color}. "
        "No medical procedures, needles, blood or distressing imagery."
    )
    return generate_image(prompt)


def _data_uri(data: bytes | None) -> str | None:
    if not data:
        return None
    mime = "image/jpeg" if data.startswith(b"\xff\xd8") else "image/webp" if data[8:12] == b"WEBP" else "image/png"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _slides(draft: Draft, fmt: str, language: str) -> list[dict]:
    words = HEADINGS.get(language, HEADINGS["en"])
    if fmt == "single_image":
        return [{"kind": "single", "heading": draft.title, "items": draft.key_takeaways[:4]}]
    return [
        {"kind": "cover", "heading": draft.title, "lead": draft.introduction},
        {"kind": "list", "heading": words["takeaways"], "items": draft.key_takeaways[:5]},
        {"kind": "list", "heading": words["guidance"], "items": draft.practical_guidance[:5]},
        {"kind": "warning", "heading": words["warning"], "items": draft.warning_signs[:5]},
        {"kind": "list", "heading": draft.call_to_action, "items": []},
    ]


def render(content: dict[str, Draft], languages: list[str], fmt: str, brand: Brand, illustration: bytes | None) -> list[Slide]:
    """One JPEG per slide per language."""
    template = _templates.get_template("slide.html.j2")
    slides: list[Slide] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": SIZE, "height": SIZE})
        for language in languages:
            rtl = language in RTL_LANGUAGES
            heading_font = RTL_FONT if rtl else brand.heading_font
            body_font = RTL_FONT if rtl else brand.body_font
            families = "&".join(f"family={quote_plus(f)}:wght@400;700" for f in dict.fromkeys([heading_font, body_font]))
            pages = _slides(content[language], fmt, language)
            for number, slide in enumerate(pages, start=1):
                html = template.render(
                    **{"lead": None, "items": [], **slide},
                    lang=language, rtl=rtl, width=SIZE, height=SIZE, brand=brand,
                    heading_font=heading_font, body_font=body_font,
                    fonts_url=f"https://fonts.googleapis.com/css2?{families}&display=swap",
                    illustration=_data_uri(illustration), logo=_data_uri(brand.logo),
                    doctor_name=brand.doctor_name, clinic=brand.clinic, disclaimer=brand.disclaimer,
                    page=number, pages=len(pages),
                )  # fmt: skip
                page.set_content(html, wait_until="networkidle")
                page.evaluate("document.fonts.ready")
                slides.append(Slide(language, number, page.screenshot(type="jpeg", quality=92)))
        browser.close()
    return slides
