from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from app.services.map_generator.exceptions import MapGeneratorError

logger = logging.getLogger(__name__)


def _ms(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


# Broadened selectors — NSPD SPA updates / shadow-like widgets / slow VPS render
SEARCH_INPUT_SELECTOR = (
    ".input-label input, label.input-label input, m-search-field input, form input[placeholder], "
    "input[type='search'], [role='searchbox'], input[placeholder*='кадастр' i], "
    "input[placeholder*='Кадастр' i], app-root input, .search-form input, .map-search input"
)


class NavigationHandler:
    NSPD_MAP_URL = "https://nspd.gov.ru/map"

    def __init__(self, page):
        self._page = page

    async def _capture_nav_debug(self, debug_dir: Path, stem: str, reason: str) -> None:
        try:
            debug_dir.mkdir(parents=True, exist_ok=True)
            url = self._page.url
            title = await self._page.title()
            png = debug_dir / f"{stem}.png"
            html_path = debug_dir / f"{stem}.html"
            await self._page.screenshot(path=str(png), full_page=True)
            html_path.write_text(await self._page.content(), encoding="utf-8")
            logger.warning(
                "[map.nav] debug saved url=%r title=%r reason=%s files=%s %s",
                url,
                title,
                reason,
                png.name,
                html_path.name,
            )
        except Exception as cap_exc:
            logger.warning("[map.nav] debug capture failed: %s", cap_exc)

    async def open_map_page(self, *, debug_dir: Path | None = None, debug_label: str = "map") -> None:
        logger.info("[map.nav] open page %s", self.NSPD_MAP_URL)
        settle_s = float(os.getenv("MAP_PAGE_SETTLE_SECONDS", "8"))
        selector_timeout_ms = _ms("MAP_SEARCH_SELECTOR_TIMEOUT_MS", 120000)
        goto_timeout_ms = _ms("MAP_PAGE_GOTO_TIMEOUT_MS", 180000)
        load_state_timeout_ms = _ms("MAP_PAGE_LOAD_STATE_TIMEOUT_MS", 60000)
        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                wait_until = "load" if attempt == 1 else "domcontentloaded"
                await self._page.goto(self.NSPD_MAP_URL, wait_until=wait_until, timeout=goto_timeout_ms)
                try:
                    await self._page.wait_for_load_state("domcontentloaded", timeout=load_state_timeout_ms)
                except Exception:
                    pass
                await asyncio.sleep(settle_s)
                await self._close_modal_if_exists()
                await self._page.wait_for_selector(SEARCH_INPUT_SELECTOR, timeout=selector_timeout_ms)
                await self._close_modal_if_exists()
                logger.info("[map.nav] open page success on attempt=%s", attempt)
                return
            except Exception as exc:
                last_error = exc
                logger.warning("[map.nav] open page failed on attempt=%s: %s", attempt, exc)
                if debug_dir is not None:
                    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                    await self._capture_nav_debug(
                        debug_dir,
                        f"{debug_label}_open_fail_a{attempt}_{ts}",
                        str(exc),
                    )
                await asyncio.sleep(2)
        raise MapGeneratorError(f"Не удалось открыть страницу карты после повторов: {last_error}")

    async def _close_modal_if_exists(self) -> None:
        try:
            close_button = await self._page.wait_for_selector(
                "button:has-text('Закрыть'), button:has-text('Принять'), button:has-text('Понятно'), "
                ".close-button, [aria-label='Закрыть'], .modal-close, button.close, [data-testid='close']",
                timeout=_ms("MAP_MODAL_CLOSE_TIMEOUT_MS", 15000),
            )
            if close_button:
                await close_button.click()
                await asyncio.sleep(1)
        except Exception:
            return

    async def search_cadastral_number(
        self,
        cadastral_number: str,
        *,
        debug_dir: Path | None = None,
        debug_label: str = "map",
    ) -> None:
        try:
            logger.info("[map.nav] search cadastral=%s", cadastral_number)
            search_input = await self._page.wait_for_selector(
                SEARCH_INPUT_SELECTOR,
                timeout=_ms("MAP_SEARCH_SELECTOR_TIMEOUT_MS", 120000),
            )
            if not search_input:
                raise RuntimeError("search input not found")
            await asyncio.sleep(1)
            await search_input.click()
            await asyncio.sleep(0.5)
            await search_input.press("Control+a")
            await asyncio.sleep(0.3)
            await search_input.type(cadastral_number, delay=100)
            await asyncio.sleep(1.5)
            await self._click_search_button(search_input)
        except Exception as exc:
            if debug_dir is not None:
                ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                safe = cadastral_number.replace(":", "_")
                await self._capture_nav_debug(
                    debug_dir,
                    f"{debug_label}_search_fail_{safe}_{ts}",
                    str(exc),
                )
            raise MapGeneratorError(f"Не удалось ввести кадастровый номер в поиск: {exc}") from exc

    async def _click_search_button(self, search_input) -> None:
        try:
            search_button = await self._page.wait_for_selector(
                "form m-button[type='submit'], form button[type='submit'], m-button[variant='filled'][type='submit']",
                timeout=_ms("MAP_SEARCH_BUTTON_TIMEOUT_MS", 15000),
            )
            if search_button:
                await search_button.click()
                await asyncio.sleep(2)
                return
            await search_input.press("Enter")
            await asyncio.sleep(2)
        except Exception:
            await search_input.press("Enter")
            await asyncio.sleep(2)

    async def wait_for_search_results(self, timeout: int | None = None) -> None:
        if timeout is None:
            timeout = _ms("MAP_SEARCH_RESULTS_TIMEOUT_MS", 90000)
        try:
            await self._page.wait_for_selector(".accordion-container, .accordion-count, m-accordion", timeout=timeout)
            await asyncio.sleep(2)
            logger.info("[map.nav] search results visible")
        except Exception:
            logger.warning("Search results not visible in timeout")

    async def save_debug_html(self, output_dir: Path, safe_cadastral: str) -> None:
        try:
            html_content = await self._page.content()
            debug_html_file = output_dir / f"{safe_cadastral}_debug.html"
            debug_html_file.write_text(html_content, encoding="utf-8")
        except Exception:
            return

    async def wait_for_map_load(self, timeout: int | None = None) -> None:
        if timeout is None:
            timeout = _ms("MAP_MAP_LOAD_TIMEOUT_MS", 180000)
        try:
            await self._page.wait_for_selector(
                "canvas, .leaflet-container, .map-container, #map, [class*='map']",
                timeout=timeout,
            )
            await asyncio.sleep(3)
            logger.info("[map.nav] map loaded")
        except Exception as exc:
            logger.warning("Map load timeout: %s", exc)
            raise MapGeneratorError(f"Не дождались загрузки карты: {exc}") from exc
