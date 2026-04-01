from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps


class ScreenshotHandler:
    def prepare_output_dir(self, output_dir: Optional[Path] = None) -> Path:
        target = Path(output_dir) if output_dir else Path("storage/tasks/maps")
        target.mkdir(parents=True, exist_ok=True)
        return target

    def get_map_file_path(self, output_dir: Path, cadastral_number: str) -> Path:
        safe = cadastral_number.replace(":", "_")
        return output_dir / f"{safe}_map.png"

    async def take_screenshot(self, page, map_file: Path) -> None:
        await page.screenshot(path=str(map_file), full_page=False)

    def crop_image(self, map_file: Path) -> None:
        try:
            img = Image.open(map_file)
            border = (550, 120, 150, 180)
            cropped = ImageOps.crop(img, border)
            cropped.save(map_file)
        except Exception:
            return
