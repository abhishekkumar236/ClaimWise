from typing import ClassVar

from bs4 import BeautifulSoup

from claimwise.ingestion.parser import Parser


class HtmlParser(Parser):
    _HIDDEN_TAGS: ClassVar[list[str]] = ["script", "style", "noscript", "template"]

    def parse(self, content: bytes) -> str:
        # Bytes, not text: BeautifulSoup picks the encoding from the page's <meta charset>.
        soup = BeautifulSoup(content, "html.parser")
        for tag in soup(self._HIDDEN_TAGS):
            tag.decompose()
        return soup.get_text("\n", strip=True)
