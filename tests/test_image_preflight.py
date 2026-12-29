import unittest
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from scripts.instagram_publish import validate_image_bytes


class CarouselImagePreflightTests(unittest.TestCase):
    @staticmethod
    def slide(text_color):
        image = Image.new("RGB", (1080, 1350), (7, 21, 46))
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=48)
        for y in (240, 430, 620, 810):
            draw.text((90, y), "Readable carousel text must stay visible", fill=text_color, font=font)
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def test_rejects_dark_text_on_navy_background(self):
        with self.assertRaisesRegex(RuntimeError, "low-contrast text"):
            validate_image_bytes(self.slide((0, 0, 0)), "unreadable.png")

    def test_accepts_light_text_on_navy_background(self):
        validate_image_bytes(self.slide((255, 255, 255)), "readable.png")

    def test_rejects_wrong_dimensions(self):
        image = Image.new("RGB", (1080, 1080), (255, 255, 255))
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        with self.assertRaisesRegex(RuntimeError, "1080x1350"):
            validate_image_bytes(buffer.getvalue(), "square.png")


if __name__ == "__main__":
    unittest.main()
