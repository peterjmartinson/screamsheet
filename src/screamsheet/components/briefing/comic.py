"""Syndicated Comic component (Calvin and Hobbes, Peanuts, etc., plus XKCD delegation)."""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests  # type: ignore[import-untyped]
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Image as RLImage, Paragraph, Spacer

from ...providers.calvin_hobbes_provider import CalvinHobbesProvider
from ...providers.gocomics_provider import (
    DEFAULT_COMICS_CACHE_DIR,
    DEFAULT_USER_AGENT,
    GoComicsProvider,
    resolve_comic_spec,
)
from ...providers.peanuts_provider import PeanutsSearchProvider
from ...providers.wrong_hands_provider import WrongHandsProvider
from ..base import ComponentLayoutSpec, ScreamsheetComponent
from ..registry import ComponentRegistry
from .xkcd import XKCDComponent

logger = logging.getLogger("screamsheet.comics.renderer")


def _convert_pil_to_grayscale(pil_img: PILImage.Image) -> PILImage.Image:
    """Convert any PIL image (including palette/RGBA GIFs & PNGs) to grayscale on a white background."""
    if pil_img.mode in ("L", "1"):
        return pil_img
    if pil_img.mode in ("RGBA", "LA") or (
        pil_img.mode == "P" and "transparency" in pil_img.info
    ):
        rgba = pil_img.convert("RGBA")
        white_bg = PILImage.new("RGBA", rgba.size, (255, 255, 255, 255))
        composited = PILImage.alpha_composite(white_bg, rgba)
        return composited.convert("L")
    return pil_img.convert("L")


@ComponentRegistry.register("comic")
class ComicComponent(ScreamsheetComponent):
    """Renders a daily comic strip (GoComics strips like Calvin and Hobbes / Peanuts, or XKCD)."""

    component_type = "comic"
    layout_spec = ComponentLayoutSpec(
        weight=0.22,
        component_family="comic",
        max_on_front_page=1,
        max_per_page=1,
        renders_own_header=True,
    )

    def __init__(
        self,
        comic: str = "calvinandhobbes",
        date: Optional[datetime] = None,
        provider: Optional[Any] = None,
        comic_data: Optional[Dict[str, Any]] = None,
        title: Optional[str] = None,
        show_date: bool = False,
        max_width: float = 520.0,
        max_height: Optional[float] = None,
        cache_dir: Optional[Path] = None,
        **kwargs: Any,
    ) -> None:
        raw_comic = comic or kwargs.pop("endpoint", None) or kwargs.pop("strip", None) or "calvinandhobbes"
        self.comic_raw = str(raw_comic).strip()
        self._is_xkcd = self.comic_raw.lower() == "xkcd"
        self.endpoint, self.default_display_title = (
            ("xkcd", "XKCD") if self._is_xkcd else resolve_comic_spec(self.comic_raw)
        )
        resolved_title = (
            str(title).strip()
            if (title is not None and str(title).strip())
            else self.default_display_title
        )
        self._explicit_title = str(title).strip() if (title is not None and str(title).strip()) else None
        self.target_date = date if date is not None else datetime.now()
        self.show_date = show_date
        self.max_width = max_width
        resolved_max_height = (
            float(max_height)
            if max_height is not None
            else (290.0 if self.endpoint == "wronghands" else 230.0)
        )
        self.max_height = resolved_max_height
        self.cache_dir = cache_dir or DEFAULT_COMICS_CACHE_DIR
        self.comic_data = comic_data

        self._xkcd_delegate: Optional[XKCDComponent] = None
        if self._is_xkcd:
            self._xkcd_delegate = XKCDComponent(
                provider=provider,
                comic_data=comic_data,
                title=resolved_title,
                max_width=max_width,
                max_height=resolved_max_height,
            )

        super().__init__(
            title=resolved_title,
            provider=provider,
            date=self.target_date,
            **kwargs,
        )
        self._setup_styles()

    def create_default_provider(self) -> Any:
        if self._is_xkcd:
            return self._xkcd_delegate.provider if self._xkcd_delegate else None
        if self.endpoint in ("peanuts", "peanuts-classics"):
            return PeanutsSearchProvider(date=self.target_date, cache_dir=self.cache_dir)
        if self.endpoint == "calvinandhobbes":
            return CalvinHobbesProvider(date=self.target_date, cache_dir=self.cache_dir)
        if self.endpoint == "wronghands":
            return WrongHandsProvider(date=self.target_date, cache_dir=self.cache_dir)
        return GoComicsProvider(comic=self.comic_raw, date=self.target_date, cache_dir=self.cache_dir)

    def _setup_styles(self) -> None:
        base = getSampleStyleSheet()
        self._title_style = ParagraphStyle(
            "ComicTitle",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=13,
            spaceBefore=4,
            spaceAfter=2,
            textColor=colors.HexColor("#111111"),
        )
        self._caption_style = ParagraphStyle(
            "ComicCaption",
            parent=base["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=8,
            leading=10,
            alignment=1,
            textColor=colors.HexColor("#444444"),
            spaceBefore=3,
            spaceAfter=3,
        )
        self._empty_style = ParagraphStyle(
            "ComicEmpty",
            parent=base["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=9.5,
            leading=11.5,
            textColor=colors.HexColor("#777777"),
        )

    def fetch_data(self) -> None:
        if self._xkcd_delegate is not None:
            self._xkcd_delegate.fetch_data()
            self.comic_data = self._xkcd_delegate.comic_data
            return
        if not self.comic_data and self.provider:
            if hasattr(self.provider, "get_comic"):
                try:
                    self.comic_data = self.provider.get_comic(date=self.target_date)
                except TypeError:
                    self.comic_data = self.provider.get_comic()

    def has_content(self) -> bool:
        if self._xkcd_delegate is not None:
            return self._xkcd_delegate.has_content()
        return True

    def _resolve_local_image(self, data: Dict[str, Any]) -> Optional[Path]:
        local_raw = data.get("local_path")
        if local_raw:
            p = Path(str(local_raw))
            if p.exists() and p.stat().st_size > 0:
                return p

        img_url = str(data.get("img", "") or "")
        if not img_url or not img_url.startswith(("http://", "https://")):
            return None

        date_tag = str(data.get("date") or self.target_date.strftime("%Y-%m-%d"))
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        local_path = self.cache_dir / f"{self.endpoint}_{date_tag}.png"
        if not local_path.exists():
            resp = requests.get(
                img_url,
                headers={"User-Agent": DEFAULT_USER_AGENT},
                timeout=15,
            )
            resp.raise_for_status()
            local_path.write_bytes(resp.content)
        return local_path

    def _prepare_scaled_image(
        self,
        data: Dict[str, Any],
        eff_max_width: float,
    ) -> Optional[RLImage]:
        try:
            local_path = self._resolve_local_image(data)
            if local_path is None:
                return None

            with PILImage.open(local_path) as pil_img:
                orig_w, orig_h = pil_img.size
                if orig_w <= 0 or orig_h <= 0:
                    return None
                if pil_img.mode not in ("L", "1"):
                    bw_path = local_path.with_name(f"{local_path.stem}_bw.png")
                    bw_img = _convert_pil_to_grayscale(pil_img)
                    bw_img.save(bw_path, format="PNG")
                    img_file_path = bw_path
                else:
                    img_file_path = local_path

            scale = min(eff_max_width / orig_w, self.max_height / orig_h, 1.25)
            target_w = orig_w * scale
            target_h = orig_h * scale

            rl_img = RLImage(str(img_file_path), width=target_w, height=target_h)
            rl_img.hAlign = "CENTER"
            return rl_img
        except Exception as exc:
            logger.error("Failed to load/scale comic image for %s: %s", self.endpoint, exc)
            return None

    def render(
        self,
        styles: Optional[Any] = None,
        max_width: Optional[float] = None,
    ) -> List[Any]:
        if self._xkcd_delegate is not None:
            return self._xkcd_delegate.render(styles=styles, max_width=max_width)

        if not self.comic_data and self.provider:
            self.fetch_data()

        provider_title = (self.comic_data or {}).get("title")
        if self._explicit_title:
            if (
                provider_title
                and str(provider_title).lower().startswith(self._explicit_title.lower() + " ")
            ):
                display_name = str(provider_title)
            else:
                display_name = self._explicit_title
        else:
            display_name = provider_title or self.default_display_title
        strip_date = (self.comic_data or {}).get("date", "")
        header_label = (
            f"{display_name} ({strip_date})"
            if (self.show_date and strip_date)
            else str(display_name)
        )

        flowables: List[Any] = [
            Paragraph(f"<b>{header_label}</b>", self._title_style),
            HRFlowable(
                width="100%",
                thickness=0.5,
                color=colors.HexColor("#333333"),
                spaceBefore=1,
                spaceAfter=4,
            ),
        ]

        if not self.comic_data:
            flowables.append(
                Paragraph(f"<i>{display_name} comic unavailable</i>", self._empty_style)
            )
            return flowables

        eff_w = min(float(max_width), self.max_width) if max_width else self.max_width
        rl_img = self._prepare_scaled_image(self.comic_data, eff_max_width=eff_w)
        if rl_img is not None:
            flowables.append(rl_img)
            flowables.append(Spacer(1, 2))
        else:
            flowables.append(
                Paragraph(f"<i>{display_name} comic image unavailable</i>", self._empty_style)
            )

        alt_text = str(self.comic_data.get("alt", "") or "").replace("\n", " ").strip()
        if alt_text:
            flowables.append(Paragraph(f"&ldquo;{alt_text}&rdquo;", self._caption_style))

        flowables.append(Spacer(1, 4))
        return flowables

    def render_markdown(self) -> str:
        if self._xkcd_delegate is not None:
            return self._xkcd_delegate.render_markdown()

        if not self.comic_data and self.provider:
            self.fetch_data()

        provider_title = (self.comic_data or {}).get("title")
        if self._explicit_title:
            if (
                provider_title
                and str(provider_title).lower().startswith(self._explicit_title.lower() + " ")
            ):
                display_name = str(provider_title)
            else:
                display_name = self._explicit_title
        else:
            display_name = provider_title or self.default_display_title
        if not self.comic_data:
            return f"## {display_name}\n\n_{display_name} comic unavailable_\n"

        img_url = self.comic_data.get("img") or self.comic_data.get("local_path") or ""
        strip_date = self.comic_data.get("date", "")
        alt_label = f"{display_name} ({strip_date})" if strip_date else str(display_name)
        lines = [
            f"## {display_name}\n",
            f"![{alt_label}]({img_url})\n",
        ]
        return "\n".join(lines)


@ComponentRegistry.register("gocomics")
class GoComicsComponent(ComicComponent):
    """Alias component registered under 'gocomics'."""

    component_type = "gocomics"
