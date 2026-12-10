class TextChunker:
    """Splits text into chunks of at most `chunk_size` characters, cutting at the most natural place it can.

    It tries paragraph breaks first, then line breaks, then sentence ends, then spaces; only a single
    "word" longer than a chunk is cut mid-word. Each chunk starts with up to `overlap` characters from the
    end of the previous one, so a sentence cut between two chunks still appears whole in one of them.

    chunk_size=20, overlap=8:  "Policy covers surgery. Claims need bills."
      -> ["Policy covers", "covers surgery.", "Claims need bills."]
    """

    _SEPARATORS = ("\n\n", "\n", ". ", " ")

    def __init__(self, chunk_size: int, overlap: int) -> None:
        if not 0 <= overlap < chunk_size:
            raise ValueError("overlap must be at least 0 and smaller than chunk_size")
        self._chunk_size = chunk_size
        self._overlap = overlap

    def chunk(self, text: str) -> list[str]:
        return self._merge(self._split(text.strip(), level=0))

    def _split(self, text: str, level: int) -> list[str]:
        """Pieces no longer than chunk_size; joined back together they give `text` exactly."""
        if len(text) <= self._chunk_size:
            return [text] if text else []
        if level == len(self._SEPARATORS):
            return [text[i : i + self._chunk_size] for i in range(0, len(text), self._chunk_size)]
        separator = self._SEPARATORS[level]
        parts = text.split(separator)
        pieces: list[str] = []
        for i, part in enumerate(parts):
            piece = part + separator if i < len(parts) - 1 else part  # keep the separator with its text
            pieces.extend(self._split(piece, level + 1))
        return pieces

    def _merge(self, pieces: list[str]) -> list[str]:
        """Packs pieces into chunks, starting each new chunk with the tail of the previous one."""
        chunks: list[str] = []
        current = ""
        for piece in pieces:
            if current and len(current) + len(piece) > self._chunk_size:
                chunks.append(current.strip())
                current = self._tail(current, room=self._chunk_size - len(piece))
            current += piece
        if current.strip():
            chunks.append(current.strip())
        return [chunk for chunk in chunks if chunk]

    def _tail(self, text: str, room: int) -> str:
        """The end of `text` to repeat at the start of the next chunk, starting at a word boundary."""
        size = min(self._overlap, room)
        if size <= 0:
            return ""
        tail = text[-size:]
        if size < len(text) and not text[-size - 1].isspace():  # the tail starts mid-word: drop that part-word
            space = tail.find(" ")
            tail = tail[space + 1 :] if space >= 0 else ""
        return tail if tail.strip() else ""
