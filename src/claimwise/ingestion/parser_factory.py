from functools import lru_cache
from .parser import Parser
from typing import Literal
from .docx_parser import DocxParser
from .html_parser import HtmlParser
from .pdf_parser import PdfParser

@lru_cache
def get_parser(parser_type: Literal["pdf", "docx", "html"]) -> Parser:
    if parser_type == "docx":
        return DocxParser() 
    elif parser_type == "html":
        return HtmlParser()
    elif parser_type == "pdf":
        return PdfParser()
    else:
        raise ValueError("Unsupported parser type")