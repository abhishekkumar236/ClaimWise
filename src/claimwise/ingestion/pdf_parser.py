from io import BytesIO

from pypdf import PdfReader

from claimwise.ingestion.parser import Parser


class PdfParser(Parser):
    def parse(self, content: bytes) -> str:
        # Scanned pages have no text layer and come back empty (that needs OCR).
        reader = PdfReader(BytesIO(content))
        return "\n\n".join(page.extract_text().strip() for page in reader.pages)
