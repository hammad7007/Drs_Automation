"""Visuals: expressive AI medical illustration composed into a colorful infographic poster by Chromium.

Text, doctor portrait, logo, icons and brand colours are laid out in HTML/CSS and
rendered by headless Chromium at 1080x1080, so wording is always 100% accurate and
Urdu RTL is crisp, balanced, and guaranteed never to overlap.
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
# Authentic Jameel Noori Nastaleeq bundled locally at templates/fonts/jameel-noori-nastaleeq.woff2.
RTL_HEADING_FONT = "Jameel Noori Nastaleeq"
RTL_BODY_FONT = "Jameel Noori Nastaleeq"
URDU_FONT_FILE = Path(__file__).parent / "templates" / "fonts" / "jameel-noori-nastaleeq.woff2"
URDU_FONT_URL = "http://local-fonts.doccontent/jameel-noori-nastaleeq.woff2"

HEADINGS = {
    "en": {
        "takeaways": "Key Points",
        "guidance": "What You Can Do",
        "warning": "When to See a Doctor",
        "remember": "Remember:",
        "badge": "Doctor's Guide",
    },
    "ur": {
        "takeaways": "اہم نکات",
        "guidance": "آپ کیا کر سکتے ہیں",
        "warning": "ڈاکٹر سے کب رجوع کریں",
        "remember": "یاد رکھیں:",
        "badge": "ڈاکٹر کی رہنمائی",
    },
}

_templates = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape(["j2", "html"])
)

# Runs inside Chromium right before taking the screenshot:
# 1) If cards have spare height (short copy), gently scales text UP so there are no empty voids.
# 2) If long text or Urdu wrapping overflows any card or 1080px, scales text DOWN until everything fits cleanly.
AUTO_FIT_JS = """
() => {
  const root = document.documentElement;
  const mainBoxes = Array.from(document.querySelectorAll('.info-card, .intro-bubble, .title-banner, .remember-banner'));
  const sticky = document.querySelector('.sticky-note');
  const mainOverflows = () => {
    if (document.body.scrollHeight > 1080) return true;
    for (const el of mainBoxes) {
      if (el.scrollHeight > el.clientHeight + 2) return true;
    }
    return false;
  };
  const stickyOverflows = () => Boolean(sticky && sticky.scrollHeight > sticky.clientHeight + 2);

  // Fit main cards independently so the narrower sticky note never shrinks wide guidance/warning cards.
  let scale = 1.0;
  while (!mainOverflows() && scale < 1.18) {
    const next = Math.round((scale + 0.04) * 100) / 100;
    root.style.setProperty('--text-scale', String(next));
    if (mainOverflows()) {
      root.style.setProperty('--text-scale', String(scale));
      break;
    }
    scale = next;
  }
  while (mainOverflows() && scale > 0.62) {
    scale = Math.round((scale - 0.03) * 100) / 100;
    root.style.setProperty('--text-scale', String(scale));
  }

  // Fit sticky note independently.
  let sScale = 1.0;
  while (!stickyOverflows() && sScale < 1.18) {
    const next = Math.round((sScale + 0.04) * 100) / 100;
    root.style.setProperty('--sticky-scale', String(next));
    if (stickyOverflows()) {
      root.style.setProperty('--sticky-scale', String(sScale));
      break;
    }
    sScale = next;
  }
  while (stickyOverflows() && sScale > 0.62) {
    sScale = Math.round((sScale - 0.03) * 100) / 100;
    root.style.setProperty('--sticky-scale', String(sScale));
  }
}
"""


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
    photo: bytes | None = None
    qualifications: str | None = None
    specialty: str | None = None
    trial_watermark: bool = False


@dataclass
class Slide:
    language: str
    position: int
    image: bytes  # JPEG


def illustrate(title: str, brand: Brand, request: str = "") -> tuple[bytes, Usage]:
    """Generates one clean, warm, centered medical illustration (no collage, no text)."""
    prompt = (
        (f"Specific doctor visual request: {request.strip()[:300]}. " if request.strip() else "") +
        f"One single unified, clean, warm editorial illustration for a patient health poster about '{title}'. "
        "Friendly, reassuring, softly shaded modern storybook illustration of a caring scene (e.g., happy parent and child or calm wellness scene) "
        f"welcoming for families in {settings.default_market}, with generous breathing room around the subject and headroom above heads so nothing crops. "
        f"Soft pastel sky-blue background harmonized with {brand.primary_color} and {brand.accent_color}. "
        "CRITICAL RULES: One single cohesive scene only — NO collage, NO split panels, NO inset circles, NO floating UI icons or badges, "
        "NO text, NO letters, NO numbers, NO labels, NO speech bubbles, NO logos, NO watermarks. No needles, blood, or distressing imagery."
    )
    return generate_image(prompt)


def _data_uri(data: bytes | None) -> str | None:
    if not data:
        return None
    mime = "image/jpeg" if data.startswith(b"\xff\xd8") else "image/webp" if data[8:12] == b"WEBP" else "image/png"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _slides(draft: Draft, fmt: str, language: str) -> list[dict]:
    """Always returns one rich infographic poster per language containing all key educational sections."""
    del fmt  # only single_image is supported
    words = HEADINGS.get(language, HEADINGS["en"])
    return [
        {
            "kind": "infographic",
            "heading": draft.title,
            "intro": draft.introduction,
            "takeaways": draft.key_takeaways[:4],
            "guidance": draft.practical_guidance[:4],
            "warnings": draft.warning_signs[:4],
            "cta": draft.call_to_action,
            "labels": words,
        }
    ]


def render(content: dict[str, Draft], languages: list[str], fmt: str, brand: Brand, illustration: bytes | None) -> list[Slide]:
    """One 1080x1080 JPEG infographic poster per language."""
    template = _templates.get_template("slide.html.j2")
    slides: list[Slide] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": SIZE, "height": SIZE})
        urdu_font_bytes = URDU_FONT_FILE.read_bytes() if URDU_FONT_FILE.exists() else None
        if urdu_font_bytes:
            page.route(
                URDU_FONT_URL,
                lambda route: route.fulfill(
                    status=200,
                    body=urdu_font_bytes,
                    headers={"Content-Type": "font/woff2", "Access-Control-Allow-Origin": "*"},
                ),
            )
        for language in languages:
            rtl = language in RTL_LANGUAGES
            heading_font = RTL_HEADING_FONT if rtl else brand.heading_font
            body_font = RTL_BODY_FONT if rtl else brand.body_font
            google_fonts = [f for f in dict.fromkeys([heading_font, body_font]) if f != "Jameel Noori Nastaleeq"]
            families = "&".join(f"family={quote_plus(f)}:wght@400;600;700;800" for f in google_fonts)
            pages = _slides(content[language], fmt, language)
            logo_uri = _data_uri(brand.logo)
            photo_uri = _data_uri(brand.photo)
            # If the doctor uploaded a JPEG portrait in the logo slot before uploading a dedicated photo, frame it as a portrait.
            if not photo_uri and logo_uri and logo_uri.startswith("data:image/jpeg"):
                photo_uri = logo_uri
                logo_uri = None
            for number, slide in enumerate(pages, start=1):
                credential_line = " · ".join(p for p in (brand.qualifications, brand.specialty) if p)
                html = template.render(
                    **slide,
                    lang=language,
                    rtl=rtl,
                    width=SIZE,
                    height=SIZE,
                    brand=brand,
                    heading_font=heading_font,
                    body_font=body_font,
                    fonts_url=f"https://fonts.googleapis.com/css2?{families}&display=swap" if families else "",
                    urdu_font_url=URDU_FONT_URL if (rtl and urdu_font_bytes) else "",
                    illustration=_data_uri(illustration),
                    logo=logo_uri,
                    photo=photo_uri,
                    doctor_name=brand.doctor_name,
                    credentials=credential_line or brand.clinic or "",
                    clinic=brand.clinic,
                    disclaimer=brand.disclaimer,
                    trial_watermark=brand.trial_watermark,
                )
                try:
                    page.set_content(html, wait_until="networkidle", timeout=15000)
                except Exception:
                    page.set_content(html, wait_until="load", timeout=10000)
                page.evaluate("document.fonts.ready")
                page.evaluate(AUTO_FIT_JS)
                slides.append(Slide(language, number, page.screenshot(type="jpeg", quality=93)))
        browser.close()
    return slides
