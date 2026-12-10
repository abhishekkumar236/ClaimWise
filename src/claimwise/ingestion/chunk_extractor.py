from claimwise.ingestion.parser import FileType
from claimwise.ingestion.parser_factory import get_parser
from claimwise.ingestion.text_chunker import TextChunker


class ChunkExtractor:
    """Document bytes in, text chunks out. This is the CPU-heavy step, so it runs in a CpuPool process.

    The object is copied (pickled) into the worker process on every call: keep its attributes small and plain.
    """

    def __init__(self, chunker: TextChunker) -> None:
        self._chunker = chunker

    def extract(self, file_type: FileType, content: bytes) -> list[str]:
        text = get_parser(file_type).parse(content)
        return self._chunker.chunk(text)
