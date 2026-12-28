"""Local PDF extraction subprocess. No Django, network calls, or rendering."""
import json
import sys

import pymupdf


MAX_PAGES = 200
MAX_CHARACTERS = 1_000_000
CORRUPT = 'The PDF is damaged or incomplete. Export it again and retry.'


def extract(data):
    if not data.startswith(b'%PDF-') or not data.rstrip().endswith(b'%%EOF'):
        return {'error': CORRUPT}
    with pymupdf.open(stream=data, filetype='pdf') as document:
        if not document.is_pdf or document.is_repaired:
            return {'error': CORRUPT}
        if document.needs_pass:
            return {'error': 'Password-protected PDFs are unsupported. Upload an unlocked copy.'}
        if document.page_count == 0:
            return {'error': 'This PDF has no pages.'}
        if document.page_count > MAX_PAGES:
            return {'error': 'Upload a PDF with at most 200 pages.'}

        pages = []
        size = 0
        for page in document:
            text = page.get_text('text', sort=True).replace(chr(0), '').strip()
            size += len(text)
            if size > MAX_CHARACTERS:
                return {'error': 'The extracted text exceeds 1,000,000 characters. Split the PDF.'}
            pages.append(text)
        if document.is_repaired:
            return {'error': CORRUPT}
        if not any(pages):
            return {'error': 'No selectable text found. Blank or scanned PDFs require a text-based copy. OCR is unavailable.'}
        return {'pages': pages}


if __name__ == '__main__':
    try:
        result = extract(sys.stdin.buffer.read())
    except Exception:
        result = {'error': CORRUPT}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))
