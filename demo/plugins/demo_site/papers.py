"""The documents the demo's site offers: one page of text each, as a PDF that can be
searched, written here because nothing else in the demo makes one from text."""
from typing import Dict, List

PAPERS: Dict[str, List[str]] = {
    'Price list 2027': [
        'Copy paper A4 80 g, box of 2500 sheets     21.50',
        'Copy paper A3 80 g, box of 1250 sheets     24.00',
        'Card A4 200 g, 100 sheets                   9.80',
        'Ballpoint pen, box of 12                    4.60',
        'Highlighter, each                           0.95',
        'Binding in cloth, each book                28.00',
        '', 'Prices without VAT. Valid until 31 December 2027.'],
    'Copy paper data sheet': [
        'Weight                80 g/m2', 'Thickness             104 microns', 'Whiteness             CIE 161',
        'Opacity               92 %', 'Printers              laser, inkjet, copiers', '',
        'Keep in its wrapper, flat, between 40 % and 60 % of humidity.'],
    'Order form': [
        'Name        ________________________________________', '',
        'Address     ________________________________________', '',
        'Code          Quantity      Notes', '', '__________    __________    ______________________', '',
        '__________    __________    ______________________', '',
        'Send it to Example Trading Ltd, 1 Market Street, Springfield.'],
}


def pdf(title: str, lines: List[str]) -> bytes:
    def text(s: str) -> str:
        return s.replace('\\', r'\\').replace('(', r'\(').replace(')', r'\)')

    body = f'BT /H 22 Tf 60 770 Td ({text(title)}) Tj ET BT /C 11 Tf 18 TL 60 725 Td '
    body += ' '.join(f'({text(line)}) Tj T*' for line in lines) + ' ET'
    objects = [
        '<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources '
        '<< /Font << /H 5 0 R /C 6 0 R >> >> >>',
        f'<< /Length {len(body)} >>\nstream\n{body}\nendstream',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>']
    out, places = '%PDF-1.4\n', []
    for number, content in enumerate(objects, 1):
        places.append(len(out))
        out += f'{number} 0 obj\n{content}\nendobj\n'
    table = len(out)
    out += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'
    out += ''.join(f'{place:010d} 00000 n \n' for place in places)
    out += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n'
    return out.encode('ascii')
