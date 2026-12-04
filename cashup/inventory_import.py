"""Parsers for POS sales mix PDFs, supplier PO/invoice PDFs, and stock take sheets."""
from __future__ import annotations

import base64
import csv
import difflib
import io
import json
import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

NUM = r'-?[\d,]+(?:\.\d+)?'


def normalize_name(value: str | None) -> str:
    """Lowercase alphanumeric key used for alias and fuzzy matching."""
    return re.sub(r'[^a-z0-9]+', ' ', (value or '').lower()).strip()


def to_dec(value, default: Decimal | None = None) -> Decimal | None:
    if value is None:
        return default
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = str(value).strip().replace(',', '')
    if not text:
        return default
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return default


def suggest_match(name: str, candidates: dict[str, int], cutoff: float = 0.6) -> int | None:
    """Best id from {normalized_name: id} for a raw name, or None."""
    key = normalize_name(name)
    if not key or not candidates:
        return None
    if key in candidates:
        return candidates[key]
    close = difflib.get_close_matches(key, list(candidates), n=1, cutoff=cutoff)
    return candidates[close[0]] if close else None


def _pdf_lines(file_storage, x_tolerance: float = 1.5) -> list[str]:
    import pdfplumber

    data = file_storage.read() if hasattr(file_storage, 'read') else file_storage
    lines: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text(x_tolerance=x_tolerance) or ''
            lines.extend(line.strip() for line in text.splitlines() if line.strip())
    return lines


def _parse_date(text: str) -> date | None:
    text = (text or '').strip()
    for fmt in ('%d.%m.%Y', '%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y', '%d %b %Y', '%d %B %Y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# POS "Item Sales" report
# ---------------------------------------------------------------------------

SALES_ROW = re.compile(
    rf'^(?P<name>.+?)\s+(?P<qty>{NUM})\s+(?P<qty_pct>{NUM})\s+(?P<gross>{NUM})\s+'
    rf'(?P<gross_pct>{NUM})\s+(?P<discount>{NUM})\s+(?P<collected>{NUM})\s+'
    rf'(?P<vat>{NUM})\s+(?P<net>{NUM})$'
)
SALES_PERIOD = re.compile(
    r'Start date:\s*(?P<start>[\d./-]+).*?End date:\s*(?P<end>[\d./-]+)', re.IGNORECASE
)


def parse_item_sales_pdf(file_storage) -> dict:
    """Return {'start': date, 'end': date, 'rows': [{name, quantity, gross, discount, net}]}."""
    lines = _pdf_lines(file_storage, x_tolerance=3)
    start = end = None
    rows = []
    for line in lines:
        period = SALES_PERIOD.search(line)
        if period:
            start = start or _parse_date(period.group('start'))
            end = end or _parse_date(period.group('end'))
            continue
        match = SALES_ROW.match(line)
        if not match:
            continue
        name = match.group('name').strip()
        if not re.search(r'[A-Za-z]', name):
            continue  # totals line
        qty = to_dec(match.group('qty'), Decimal('0'))
        if qty == 0:
            continue
        rows.append({
            'name': name,
            'quantity': qty,
            'gross': to_dec(match.group('gross')),
            'discount': to_dec(match.group('discount')),
            'net': to_dec(match.group('net')),
        })
    return {'start': start, 'end': end, 'rows': rows}


def parse_sales_csv(file_storage) -> dict:
    """CSV fallback: needs an item/name column and a quantity column."""
    headers, records = read_csv(file_storage)
    name_col = _find_col(headers, ('item', 'name', 'description', 'product'))
    qty_col = _find_col(headers, ('quantity', 'qty', 'sold', 'count'))
    net_col = _find_col(headers, ('net',))
    gross_col = _find_col(headers, ('gross',))
    if name_col is None or qty_col is None:
        raise ValueError('CSV needs an Item/Name column and a Quantity column')
    rows = []
    for rec in records:
        name = (rec[name_col] if name_col < len(rec) else '').strip()
        qty = to_dec(rec[qty_col] if qty_col < len(rec) else None, Decimal('0'))
        if not name or not qty:
            continue
        rows.append({
            'name': name,
            'quantity': qty,
            'gross': to_dec(rec[gross_col]) if gross_col is not None and gross_col < len(rec) else None,
            'discount': None,
            'net': to_dec(rec[net_col]) if net_col is not None and net_col < len(rec) else None,
        })
    return {'start': None, 'end': None, 'rows': rows}


# ---------------------------------------------------------------------------
# Supplier purchase order / invoice
# ---------------------------------------------------------------------------

INVOICE_ROW = re.compile(
    rf'^(?P<desc>.+?)\s+(?P<qty>{NUM})\s+(?P<price>{NUM})\s+(?P<disc>{NUM})%\s+'
    rf'(?P<tax>Tax\s*Exempt|Zero\s*Rated|{NUM}%|No\s*Tax)\s+(?P<amount>{NUM})$',
    re.IGNORECASE,
)
SIMPLE_INVOICE_ROW = re.compile(
    rf'^(?P<desc>.*[A-Za-z].*?)\s+(?P<qty>{NUM})\s+(?P<price>{NUM})\s+(?P<amount>{NUM})$'
)
REFERENCE = re.compile(r'\b((?:PO|INV|IN|SI|TI)[-/ ]?\d[\w/-]*)\b', re.IGNORECASE)
DATE_TEXT = re.compile(r'\b(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{1,2}[./-]\d{1,2}[./-]\d{4})\b')
TOTAL_LINE = re.compile(rf'^TOTAL\b[^\d]*?(?P<total>{NUM})\s*$', re.IGNORECASE)
HEADER_WORDS = ('purchase order', 'invoice', 'delivery date', 'tel', 'tin', 'vat', 'seychelles',
                'registered office', 'description', 'attention', 'address', 'telephone')


def parse_purchase_order_pdf(file_storage) -> dict:
    """Return {'supplier', 'reference', 'date', 'total', 'rows': [...]}."""
    lines = _pdf_lines(file_storage, x_tolerance=1.5)
    rows = []
    reference = None
    doc_date = None
    total = None
    supplier = None

    for idx, line in enumerate(lines):
        match = INVOICE_ROW.match(line)
        if match:
            rows.append({
                'description': match.group('desc').strip(),
                'quantity': to_dec(match.group('qty'), Decimal('0')),
                'unit_price': to_dec(match.group('price'), Decimal('0')),
                'tax': re.sub(r'\s+', ' ', match.group('tax')).strip(),
                'amount': to_dec(match.group('amount'), Decimal('0')),
            })
            continue
        if reference is None:
            ref = REFERENCE.search(line)
            if ref:
                reference = ref.group(1)
        if doc_date is None:
            found = DATE_TEXT.search(line)
            if found:
                doc_date = _parse_date(found.group(1))
        total_match = TOTAL_LINE.match(line)
        if total_match and 'tax' not in line.lower():
            total = to_dec(total_match.group('total'))
        if supplier is None and line.lower().startswith('delivery date') and idx + 1 < len(lines):
            candidate = lines[idx + 1]
            if not any(word in candidate.lower() for word in HEADER_WORDS):
                supplier = candidate

    if not rows:
        for line in lines:
            match = SIMPLE_INVOICE_ROW.match(line)
            if match and not line.lower().startswith(('subtotal', 'total')):
                rows.append({
                    'description': match.group('desc').strip(),
                    'quantity': to_dec(match.group('qty'), Decimal('0')),
                    'unit_price': to_dec(match.group('price'), Decimal('0')),
                    'tax': '',
                    'amount': to_dec(match.group('amount'), Decimal('0')),
                })

    return {'supplier': supplier, 'reference': reference, 'date': doc_date,
            'total': total, 'rows': rows}


def parse_invoice_csv(file_storage) -> dict:
    headers, records = read_csv(file_storage)
    desc_col = _find_col(headers, ('description', 'item', 'product', 'name'))
    qty_col = _find_col(headers, ('quantity', 'qty'))
    price_col = _find_col(headers, ('unit price', 'price', 'rate', 'cost'))
    amount_col = _find_col(headers, ('amount', 'total', 'line total'))
    if desc_col is None or qty_col is None:
        raise ValueError('CSV needs a Description column and a Quantity column')
    rows = []
    for rec in records:
        def cell(col):
            return rec[col] if col is not None and col < len(rec) else None
        desc = (cell(desc_col) or '').strip()
        qty = to_dec(cell(qty_col), Decimal('0'))
        if not desc or not qty:
            continue
        price = to_dec(cell(price_col), Decimal('0'))
        amount = to_dec(cell(amount_col), None)
        rows.append({
            'description': desc,
            'quantity': qty,
            'unit_price': price,
            'tax': '',
            'amount': amount if amount is not None else qty * price,
        })
    return {'supplier': None, 'reference': None, 'date': None, 'total': None, 'rows': rows}


# ---------------------------------------------------------------------------
# Stock take sheets (xlsx, csv, scanned PDF / photo)
# ---------------------------------------------------------------------------
# Manual count sheets (the printed bar form): product name in column 0,
# pack size in column 2 (330ML, 2LT), physical count in column 5.

STOCK_NAME_COL = 0
STOCK_SIZE_COL = 2
STOCK_COUNT_COL = 5
SIZE_TOKEN = re.compile(r'^\d+(?:\.\d+)?\s*(ml|mil|lt|l|ltr|cl|g|kg|bot|btl|can)?s?$', re.I)
HEADING_WORDS = {
    'product', 'item', 'description', 'beers', 'soft drinks', 'spirits',
    'mixers', 'category', 'size', 'count', 'qty', 'cost', 'closing balance',
    'stock take', 'stocktake', 'location', 'date', 'counted by', 'checked by',
    'vodka', 'vodca', 'gin', 'whisky', 'whiskey', 'brandy', 'cognac',
    'brandy cognac', 'tequila', 'tiquila', 'liqueur', 'inventory valuation sheet',
}
COUNT_HEADERS = {
    'physical count', 'count', 'counted', 'closing balance', 'closing',
    'qty', 'quantity',
}


def parse_stock_take_file(file_storage) -> list[dict]:
    """Return counted rows: description, count, optional item_id / product_name / size."""
    filename = (getattr(file_storage, 'filename', '') or '').lower()
    if filename.endswith(('.pdf', '.jpg', '.jpeg', '.png', '.webp')):
        table = _stock_take_visual_table(file_storage, filename)
        rows = _parse_positional_stock_rows(table)
        if rows:
            return rows
        raise ValueError('Could not read product names and counts from that scan.')
    if filename.endswith(('.xlsx', '.xlsm')):
        table = _xlsx_rows(file_storage)
    else:
        headers, records = read_csv(file_storage)
        table = [headers] + records

    header_rows = _parse_headered_stock_rows(table)
    if header_rows:
        return header_rows
    positional = _parse_positional_stock_rows(table)
    if positional:
        return positional
    raise ValueError(
        'Could not find stock counts. Use a sheet with Description and Physical Count, '
        'or the printed count form (name in column 1, size in column 3, count in column 6).'
    )


def _parse_headered_stock_rows(table: list[list]) -> list[dict]:
    header_idx = None
    for idx, row in enumerate(table[:30]):
        cells = [normalize_name(str(c)) if c is not None else '' for c in row]
        if 'description' in cells and any(c in COUNT_HEADERS for c in cells):
            header_idx = idx
            break
    if header_idx is None:
        return []

    header = [normalize_name(str(c)) if c is not None else '' for c in table[header_idx]]
    desc_col = header.index('description')
    count_col = next(i for i, c in enumerate(header) if c in COUNT_HEADERS)
    id_col = header.index('item id') if 'item id' in header else None

    results = []
    for row in table[header_idx + 1:]:
        def cell(col):
            return row[col] if col is not None and col < len(row) else None
        desc = str(cell(desc_col) or '').strip()
        count = _eval_count(cell(count_col))
        if not desc or count is None:
            continue
        item_id = None
        raw_id = cell(id_col)
        if raw_id not in (None, ''):
            try:
                item_id = int(float(raw_id))
            except (TypeError, ValueError):
                item_id = None
        results.append({
            'item_id': item_id,
            'description': desc,
            'product_name': desc,
            'size': None,
            'count': count,
        })
    return results


def _cell_text(value) -> str:
    if value is None:
        return ''
    return re.sub(r'\s+', ' ', str(value).replace('\n', ' ')).strip()


def _is_heading(text: str) -> bool:
    key = normalize_name(text)
    if not key or key in HEADING_WORDS:
        return True
    if key.endswith('s') and key[:-1] in HEADING_WORDS:
        return True
    return False


def _eval_count(value) -> Decimal | None:
    """Parse 12, 40+1400, or 2100 + 950 + 700. Ignore costs like 0.36."""
    text = _cell_text(value).lower().replace(',', ' ').replace('and', '+').replace('&', '+')
    text = re.sub(r'[^0-9.+]', '', text)
    text = re.sub(r'\++', '+', text).strip('+')
    if not text:
        return None
    total = Decimal(0)
    parts = 0
    for part in text.split('+'):
        part = part.strip().rstrip('.')
        if not part:
            continue
        number = to_dec(part)
        if number is None:
            return None
        total += number
        parts += 1
    if parts == 0:
        return None
    if parts == 1 and 0 < total < 1:
        return None
    return total


def _row_count(row: list[str]) -> Decimal | None:
    count = _eval_count(row[STOCK_COUNT_COL])
    if count is not None:
        return count
    for cell in reversed(row[3:]):
        if _eval_count(cell) is not None and ('+' in cell or re.search(r'\d{2,}', cell)):
            return _eval_count(cell)
    return None


def _parse_positional_stock_rows(table: list[list]) -> list[dict]:
    """Printed bar sheet: col 0 name, col 2 size, col 5 count. Blank names inherit the last product."""
    results = []
    last_name = ''
    for raw in table:
        row = [_cell_text(c) for c in (raw or [])]
        while len(row) <= STOCK_COUNT_COL:
            row.append('')
        name = row[STOCK_NAME_COL]
        size = row[STOCK_SIZE_COL]
        if size and re.fullmatch(r'\d+(?:\.\d+)?', size):
            size = ''
        count = _row_count(row)
        if name and _is_heading(name) and not SIZE_TOKEN.match(name):
            last_name = ''
            continue
        if count is None:
            continue
        if SIZE_TOKEN.match(name) and not size:
            size, name = name, ''
        if name:
            last_name = name
        product = last_name
        if not product:
            continue
        label = ' '.join(part for part in (product, size) if part)
        results.append({
            'item_id': None,
            'description': label,
            'product_name': product,
            'size': size or None,
            'count': count,
        })
    return results


def _stock_take_visual_table(file_storage, filename: str) -> list[list]:
    data = file_storage.read() if hasattr(file_storage, 'read') else file_storage
    table = _pdf_embedded_tables(data) if filename.endswith('.pdf') else []
    if table:
        parsed = _parse_positional_stock_rows(table)
        if parsed:
            return table
    images = _stock_take_images(data, filename)
    return _vision_stock_table(images)


def _pdf_embedded_tables(data: bytes) -> list[list]:
    import pdfplumber

    rows: list[list] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables() or []:
                rows.extend(table or [])
    return rows


def _as_jpeg(image, longest: int = 1800) -> bytes:
    if image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    else:
        image = image.convert('RGB')
    side = max(image.size)
    if side > longest:
        scale = longest / side
        image = image.resize((int(image.width * scale), int(image.height * scale)))
    out = io.BytesIO()
    image.save(out, format='JPEG', quality=82)
    return out.getvalue()


def _stock_take_images(data: bytes, filename: str) -> list[bytes]:
    from PIL import Image

    pages = []
    if filename.endswith('.pdf'):
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if not pdf.pages:
                raise ValueError('That PDF has no pages.')
            for page in pdf.pages:
                pages.append(page.to_image(resolution=130).original)
    else:
        pages.append(Image.open(io.BytesIO(data)))

    images: list[bytes] = []
    for image in pages:
        if image.height > image.width * 1.25:
            overlap = int(image.height * 0.05)
            bands = 3
            for idx in range(bands):
                top = 0 if idx == 0 else int(image.height * idx / bands) - overlap
                bottom = image.height if idx == bands - 1 else int(image.height * (idx + 1) / bands) + overlap
                images.append(_as_jpeg(image.crop((0, top, image.width, bottom))))
        else:
            images.append(_as_jpeg(image))
    return images


def _map_vision_row(raw) -> list[str] | None:
    if isinstance(raw, dict):
        return [
            raw.get('name') or raw.get('product') or raw.get('description') or '',
            '',
            raw.get('size') or raw.get('unit') or '',
            '',
            '',
            raw.get('count') or raw.get('qty') or raw.get('quantity') or raw.get('closing') or '',
        ]
    if isinstance(raw, list):
        mapped = [_cell_text(c) for c in raw]
        while len(mapped) <= STOCK_COUNT_COL:
            mapped.append('')
        if not mapped[STOCK_COUNT_COL] and len(raw) >= 3:
            mapped[STOCK_COUNT_COL] = _cell_text(raw[-1])
            mapped[STOCK_SIZE_COL] = mapped[STOCK_SIZE_COL] or _cell_text(raw[1] if len(raw) > 1 else '')
        return mapped
    return None


def _vision_stock_table(images: list[bytes]) -> list[list]:
    from cashup.stock.voice import OPENAI_CHAT_URL, _api_key
    from urllib import error as urlerror
    from urllib import request as urlrequest

    api_key = _api_key()
    if not api_key:
        raise ValueError(
            'This stock take is a scan. Set OPENAI_API_KEY to read it, '
            'or upload Excel/CSV instead.'
        )
    model = os.environ.get('OPENAI_PARSE_MODEL', 'gpt-4o').strip() or 'gpt-4o'
    seen: dict[str, list[str]] = {}
    last_error = None
    for image in images:
        payload = json.dumps({
            'model': model,
            'temperature': 0,
            'response_format': {'type': 'json_object'},
            'messages': [
                {
                    'role': 'system',
                    'content': (
                        'Read an Inventory Valuation / stock-take scan. '
                        'Return JSON {"rows":[{"name":"","size":"","count":""}]}. '
                        'name = Description (first column). '
                        'size = Size column unit, usually ml. '
                        'count = HANDWRITTEN Closing Balance only. '
                        'If handwriting is 40 + 1400, return "40+1400". '
                        'Never copy printed opening/size figures (1060, 1200, 2180) or cost (0.36). '
                        'Skip category headings and rows with no handwriting. '
                        'Do not invent counts. Include every handwritten row you can see.'
                    ),
                },
                {
                    'role': 'user',
                    'content': [
                        {
                            'type': 'text',
                            'text': 'Extract every product with a handwritten Closing Balance.',
                        },
                        {
                            'type': 'image_url',
                            'image_url': {
                                'url': 'data:image/jpeg;base64,' + base64.b64encode(image).decode('ascii'),
                            },
                        },
                    ],
                },
            ],
        }).encode('utf-8')
        req = urlrequest.Request(
            OPENAI_CHAT_URL,
            data=payload,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        try:
            with urlrequest.urlopen(req, timeout=120) as resp:
                payload_out = json.loads(resp.read().decode('utf-8'))
            parsed = json.loads(payload_out['choices'][0]['message']['content'])
        except urlerror.HTTPError as exc:
            detail = exc.read().decode('utf-8', errors='ignore')[:240]
            last_error = ValueError(f'Could not read the scanned stock take ({exc.code}). {detail}')
            continue
        except (urlerror.URLError, TimeoutError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            last_error = ValueError('Could not read the scanned stock take. Try a clearer photo or Excel.')
            last_error.__cause__ = exc
            continue
        rows = parsed.get('rows') if isinstance(parsed, dict) else None
        if not isinstance(rows, list):
            continue
        for raw in rows:
            mapped = _map_vision_row(raw)
            if not mapped:
                continue
            name_key = normalize_name(mapped[0])
            count_key = _cell_text(mapped[5])
            if not name_key or not count_key:
                continue
            seen[name_key] = mapped
    table = list(seen.values())
    if not table:
        raise last_error or ValueError('The scan did not return any count rows.')
    return table


def _xlsx_rows(file_storage) -> list[list]:
    import openpyxl

    data = file_storage.read()
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    ws = wb.active
    return [list(row) for row in ws.iter_rows(values_only=True)]


# ---------------------------------------------------------------------------
# CSV helpers
# ---------------------------------------------------------------------------

def read_csv(file_storage) -> tuple[list[str], list[list[str]]]:
    raw = file_storage.read()
    for encoding in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=',;\t|')
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        return [], []
    return [c.strip() for c in rows[0]], rows[1:]


def _find_col(headers: list[str], names: tuple[str, ...]) -> int | None:
    keys = [normalize_name(h) for h in headers]
    for name in names:
        if name in keys:
            return keys.index(name)
    for name in names:
        for idx, key in enumerate(keys):
            if name in key:
                return idx
    return None


WEEK_DAY_KEYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')


def parse_requisition_week_file(file_storage) -> dict:
    """Read a scanned weekly requisition grid into outlet, week_start, and day quantities."""
    filename = (getattr(file_storage, 'filename', '') or '').lower()
    if not filename.endswith(('.pdf', '.jpg', '.jpeg', '.png', '.webp')):
        raise ValueError('Upload a photo or PDF of the weekly requisition sheet.')
    data = file_storage.read() if hasattr(file_storage, 'read') else file_storage
    images = _stock_take_images(data, filename)
    return _vision_requisition_week(images)


def _vision_requisition_week(images: list[bytes]) -> dict:
    from cashup.stock.voice import OPENAI_CHAT_URL, _api_key
    from urllib import error as urlerror
    from urllib import request as urlrequest

    api_key = _api_key()
    if not api_key:
        raise ValueError('This requisition is a scan. Set OPENAI_API_KEY to read it.')
    model = os.environ.get('OPENAI_PARSE_MODEL', 'gpt-4o').strip() or 'gpt-4o'
    merged: dict[str, dict] = {}
    outlet = ''
    week_start = ''
    last_error = None
    for image in images:
        payload = json.dumps({
            'model': model,
            'temperature': 0,
            'response_format': {'type': 'json_object'},
            'messages': [
                {
                    'role': 'system',
                    'content': (
                        'Read a handwritten weekly Store Room requisition. '
                        'Return JSON {"outlet":"","week_start":"YYYY-MM-DD",'
                        '"rows":[{"name":"","mon":"","tue":"","wed":"","thu":"","fri":"","sat":"","sun":""}]}. '
                        'outlet is Main Bar, Chill Grill, or Peace Bar. '
                        'week_start is the Monday date if printed. '
                        'name is the printed item. Day cells are HANDWRITTEN quantities only. '
                        'If a cell is 24 or x24 return "24". Skip rows with no handwriting. '
                        'Do not invent quantities.'
                    ),
                },
                {
                    'role': 'user',
                    'content': [
                        {'type': 'text', 'text': 'Extract handwritten weekly requisition quantities.'},
                        {
                            'type': 'image_url',
                            'image_url': {
                                'url': 'data:image/jpeg;base64,' + base64.b64encode(image).decode('ascii'),
                            },
                        },
                    ],
                },
            ],
        }).encode('utf-8')
        req = urlrequest.Request(
            OPENAI_CHAT_URL,
            data=payload,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        try:
            with urlrequest.urlopen(req, timeout=120) as resp:
                payload_out = json.loads(resp.read().decode('utf-8'))
            parsed = json.loads(payload_out['choices'][0]['message']['content'])
        except urlerror.HTTPError as exc:
            detail = exc.read().decode('utf-8', errors='ignore')[:240]
            last_error = ValueError(f'Could not read the requisition scan ({exc.code}). {detail}')
            continue
        except (urlerror.URLError, TimeoutError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            last_error = ValueError('Could not read the scanned requisition. Try a clearer photo.')
            last_error.__cause__ = exc
            continue
        if not isinstance(parsed, dict):
            continue
        outlet = outlet or str(parsed.get('outlet') or '').strip()
        week_start = week_start or str(parsed.get('week_start') or '').strip()
        for raw in parsed.get('rows') or []:
            if not isinstance(raw, dict):
                continue
            name = _cell_text(raw.get('name') or raw.get('item') or raw.get('product'))
            if not name:
                continue
            key = normalize_name(name)
            row = merged.setdefault(key, {'name': name, **{day: '' for day in WEEK_DAY_KEYS}})
            for day in WEEK_DAY_KEYS:
                qty = _cell_text(raw.get(day) or raw.get(day.title()) or '')
                if qty and not row[day]:
                    row[day] = qty
    rows = [row for row in merged.values() if any(row[day] for day in WEEK_DAY_KEYS)]
    if not rows:
        raise last_error or ValueError('The scan did not return any requested quantities.')
    return {'outlet': outlet, 'week_start': week_start, 'rows': rows}
