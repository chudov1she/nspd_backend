from __future__ import annotations

import importlib
import os

from app.services.map_generator.click_handler import ClickHandler
from app.services.map_generator.exceptions import MapGeneratorError
from app.services.map_generator.navigation import NavigationHandler
from app.services.map_generator.screenshot import ScreenshotHandler


class MapGenerator:
    def __init__(self):
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._navigation = None
        self._click_handler = None
        self._screenshot_handler = None
        self._service = None

    async def _init_browser(self) -> None:
        try:
            playwright_async_api = importlib.import_module("playwright.async_api")
            async_playwright = getattr(playwright_async_api, "async_playwright")
        except Exception as exc:
            raise MapGeneratorError(f"Playwright import failed: {exc}") from exc

        if self._browser is not None:
            return

        self._playwright = await async_playwright().start()
        headless = os.getenv("PLAYWRIGHT_HEADLESS", "false").lower() in ("1", "true", "yes")
        # Docker / Linux: default Chromium sandbox often fails; small /dev/shm breaks Chrome
        chromium_args = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
        ]
        self._browser = await self._playwright.chromium.launch(
            headless=headless,
            args=chromium_args,
        )
        self._context = await self._browser.new_context(ignore_https_errors=True, viewport={"width": 1920, "height": 1080})
        self._page = await self._context.new_page()
        await self._page.set_extra_http_headers({"Accept-Language": "ru-RU,ru;q=0.9"})
        self._navigation = NavigationHandler(self._page)
        self._click_handler = ClickHandler(self._page)
        self._screenshot_handler = ScreenshotHandler()

    async def close(self) -> None:
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._navigation = None
        self._click_handler = None
        self._screenshot_handler = None
        self._service = None

    @property
    def page(self):
        return self._page

    @property
    def navigation(self) -> NavigationHandler:
        if self._navigation is None:
            raise MapGeneratorError("Map generator is not initialized")
        return self._navigation

    @property
    def click_handler(self) -> ClickHandler:
        if self._click_handler is None:
            raise MapGeneratorError("Map generator is not initialized")
        return self._click_handler

    @property
    def screenshot_handler(self) -> ScreenshotHandler:
        if self._screenshot_handler is None:
            raise MapGeneratorError("Map generator is not initialized")
        return self._screenshot_handler
