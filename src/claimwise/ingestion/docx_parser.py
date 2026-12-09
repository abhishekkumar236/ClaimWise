from io import BytesIO

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from claimwise.ingestion.parser import Parser


class DocxParser(Parser):
    def parse(self, content: bytes) -> str:
        # Paragraphs and tables in document order (policy wordings keep limits in tables).
        blocks = [
            block.text if isinstance(block, Paragraph) else self._table_text(block)
            for block in Document(BytesIO(content)).iter_inner_content()
        ]
        return "\n".join(block for block in blocks if block.strip())

    def _table_text(self, table: Table) -> str:
        # One line per row: "Room rent | 1% of sum insured"
        return "\n".join(
            " | ".join(cell.text.strip() for cell in row.cells) for row in table.rows
        )
