from pathlib import Path

import pytesseract
from PIL import Image

pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

img = Image.open(Path(__file__).with_name('test_image.png'))
text = pytesseract.image_to_string(img, lang='kor+eng')
print(text)
