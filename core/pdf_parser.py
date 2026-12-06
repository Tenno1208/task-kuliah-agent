import io
from pypdf import PdfReader

def extract_and_chunk_pdf(pdf_bytes: bytes, chunk_size: int = 1000, overlap: int = 150) -> list[str]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    full_text = ""
    for page in reader.pages:
        text = page.extract_text()
        if text:
            full_text += text + "\n"
            
    chunks = []
    start = 0
    while start < len(full_text):
        end = start + chunk_size
        chunks.append(full_text[start:end].strip())
        start += (chunk_size - overlap)
    return [c for c in chunks if len(c) > 50]