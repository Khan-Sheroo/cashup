"""Read a handwritten daily cash-up notebook and map it onto CashUp fields."""
from __future__ import annotations

import base64
import json
import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from cashup.inventory_import import _stock_take_images, normalize_name
from cashup.settings_util import EUR_TO_SCR, USD_TO_SCR

ZERO = Decimal('0.00')
MONEY = Decimal('0.01')

STAFF_ALIASES = {
    'chill grill': 'chill grill',
    'chillgrill': 'chill grill',
    'peace bar': 'peace bar',
    'peacebar': 'peace bar',
    'beach bed': 'beach bed',
    'beach beds': 'beach bed',
    'beachbeds': 'beach bed',
    'beach': 'beach bed',
    'beds': 'beach bed',
    'b bed': 'beach bed',
    'b beds': 'beach bed',
    'beach bd': 'beach bed',
    'restaurant': 'restaurant',
    'resto': 'restaurant',
    'restuarant': 'restaurant',
    'restaurangt': 'restaurant',
}

_BLANK = {'', 'n/a', 'na', 'nil', 'none', '-', '—'}


def parse_money(value) -> Decimal | None:
    """Handwritten money, a sum such as 1150+7405, or N/A as zero."""
    if value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value)).quantize(MONEY)
    text = str(value).strip()
    if not text or text.lower().replace(' ', '') in _BLANK:
        return ZERO
    text = text.replace('€', '').replace('$', '')
    text = re.sub(r'\bSCR\b', '', text, flags=re.I)
    if '+' in text:
        total = ZERO
        for part in text.split('+'):
            amount = parse_money(part)
            if amount is None:
                return None
            total += amount
        return total.quantize(MONEY)
    match = re.search(r'-?\d[\d,]*\.?\d*', text.replace(' ', ''))
    if not match:
        return None
    try:
        return Decimal(match.group(0).replace(',', '')).quantize(MONEY)
    except (InvalidOperation, ValueError):
        return None


def nearby_date(parsed: date, today: date | None = None) -> date:
    """If OCR put the wrong century/year, pick the same month/day nearest today."""
    today = today or date.today()
    if abs((parsed - today).days) <= 120:
        return parsed
    candidates = [parsed]
    for year in (today.year, today.year - 1, today.year + 1):
        try:
            candidates.append(parsed.replace(year=year))
        except ValueError:
            continue
    return min(candidates, key=lambda day: abs((day - today).days))


def parse_date(value, today: date | None = None) -> date | None:
    text = str(value or '').strip()
    if not text:
        return None
    parsed = None
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%d/%m/%y'):
        try:
            parsed = datetime.strptime(text, fmt).date()
            break
        except ValueError:
            continue
    if parsed is None:
        return None
    return nearby_date(parsed, today)


def parse_cashup_notebook(file_storage) -> dict:
    """Vision-read a notebook photo/PDF into outlet rows and terminal batches."""
    filename = (getattr(file_storage, 'filename', '') or '').lower()
    if not filename.endswith(('.pdf', '.jpg', '.jpeg', '.png', '.webp')):
        raise ValueError('Upload a photo or PDF of the cash-up notebook.')
    data = file_storage.read() if hasattr(file_storage, 'read') else file_storage
    images = _stock_take_images(data, filename)
    return _vision_cashup_notebook(images)


def _vision_cashup_notebook(images: list[bytes]) -> dict:
    from urllib import error as urlerror
    from urllib import request as urlrequest

    from cashup.stock.voice import OPENAI_CHAT_URL, _api_key

    api_key = _api_key()
    if not api_key:
        raise ValueError('This notebook is a scan. Set OPENAI_API_KEY to read it.')
    model = os.environ.get('OPENAI_PARSE_MODEL', 'gpt-4o').strip() or 'gpt-4o'
    merged_outlets: dict[str, dict] = {}
    batches: dict[str, list] = {}
    notebook_date = ''
    notes = []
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
                        'Read a handwritten daily cash-up notebook. '
                        'Return JSON {'
                        '"date":"DD/MM/YYYY",'
                        '"outlets":[{'
                        '"name":"Chill Grill|Peace Bar|Beach Beds|Restaurant",'
                        '"cash_scr":"","cash_usd":"","cash_eur":"",'
                        '"cash_total_scr":"","credit_card":"","credit_sale":"",'
                        '"turnover":"","included_tips":""'
                        '}],'
                        '"terminals":[{"id":"80002787","amounts":["4030"]}],'
                        '"day_total_including_tips":"","day_total_excluding_tips":"",'
                        '"notes":""'
                        '}. '
                        'Sections are Chill Grill, Peace Bar, Beach Beds, Restaurant. '
                        'Always return all four sections, including Beach Beds, even when a figure is 0 or N/A. '
                        'Do not merge one section into another. '
                        'CASH €70 (980) means cash_eur=70 (980 is the SCR equivalent, not a second cash figure). '
                        'SCR 1540 is cash_scr. TOTAL CASH is cash_total_scr. '
                        'CCARD / CARD / CARD SALES is credit_card. CREDIT SALES is credit_sale. '
                        'An 8-digit number such as 80002787 is a card-machine terminal. '
                        'Amounts after it, including 1150+7405+1620, go in terminals[].amounts. '
                        'N/A cash is 0. Do not invent figures. Keep commas in thousands if written.'
                    ),
                },
                {
                    'role': 'user',
                    'content': [
                        {'type': 'text', 'text': 'Extract every outlet, cash, card, and terminal batch from this notebook page.'},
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
            last_error = ValueError(f'Could not read the cash-up notebook ({exc.code}). {detail}')
            continue
        except (urlerror.URLError, TimeoutError, KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            last_error = ValueError('Could not read the scanned notebook. Try a clearer photo.')
            last_error.__cause__ = exc
            continue
        if not isinstance(parsed, dict):
            continue
        notebook_date = notebook_date or str(parsed.get('date') or '').strip()
        if parsed.get('notes'):
            notes.append(str(parsed.get('notes')).strip())
        for raw in _outlet_records(parsed.get('outlets')):
            name = _outlet_name(raw)
            key = normalize_name(name)
            if not key:
                continue
            merged_outlets.setdefault(key, {**raw, 'name': name})
            dest = merged_outlets[key]
            for field in (
                'cash_scr', 'cash_usd', 'cash_eur', 'cash_total_scr',
                'credit_card', 'credit_sale', 'turnover', 'included_tips',
            ):
                if not dest.get(field) and raw.get(field):
                    dest[field] = raw[field]
        for raw in parsed.get('terminals') or []:
            if not isinstance(raw, dict):
                continue
            terminal_id = re.sub(r'\D', '', str(raw.get('id') or ''))
            if len(terminal_id) < 7:
                continue
            amounts = raw.get('amounts') if isinstance(raw.get('amounts'), list) else [raw.get('total') or raw.get('amount')]
            batches.setdefault(terminal_id, [])
            for amount in amounts:
                if amount not in (None, ''):
                    batches[terminal_id].append(amount)
        for field in ('day_total_including_tips', 'day_total_excluding_tips'):
            if parsed.get(field) and field not in notes:
                notes.append(f'{field.replace("_", " ")}: {parsed[field]}')
    if not merged_outlets and not batches:
        raise last_error or ValueError('The scan did not return any cash-up figures.')
    return {
        'date': notebook_date,
        'outlets': list(merged_outlets.values()),
        'terminals': [
            {'id': terminal_id, 'amounts': amounts}
            for terminal_id, amounts in batches.items()
        ],
        'notes': ' '.join(part for part in notes if part),
    }


EXPECTED_OUTLETS = (
    ('chill grill', 'Chill Grill'),
    ('peace bar', 'Peace Bar'),
    ('beach bed', 'Beach Beds'),
    ('restaurant', 'Restaurant'),
)


def _outlet_name(raw: dict) -> str:
    for field in ('name', 'outlet', 'section', 'department'):
        value = str(raw.get(field) or '').strip()
        if value:
            return value
    return ''


def _outlet_records(outlets) -> list[dict]:
    """Accept a list of outlet objects, or a dict keyed by outlet name."""
    if isinstance(outlets, dict):
        records = []
        for key, value in outlets.items():
            if isinstance(value, dict):
                records.append({**value, 'name': _outlet_name(value) or str(key)})
            else:
                records.append({'name': str(key), 'turnover': value})
        return records
    if not isinstance(outlets, list):
        return []
    return [raw for raw in outlets if isinstance(raw, dict)]


def match_staff(name: str, staff_rows) -> object | None:
    key = STAFF_ALIASES.get(normalize_name(name), normalize_name(name))
    if not key:
        return None
    by_name = {normalize_name(staff.name): staff for staff in staff_rows}
    if key in by_name:
        return by_name[key]
    candidates = []
    for staff_key, staff in by_name.items():
        if staff_key and (staff_key in key or key in staff_key):
            candidates.append((len(staff_key), staff))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def missing_outlet_labels(rows) -> list[str]:
    """Department names that were not matched to a staff cash-up."""
    found = set()
    for row in rows or []:
        if not row.get('staff_id'):
            continue
        name = row.get('staff_name') or row.get('outlet') or ''
        key = STAFF_ALIASES.get(normalize_name(name), normalize_name(name))
        found.add(key)
    return [label for key, label in EXPECTED_OUTLETS if key not in found]


def _money_or_zero(value) -> Decimal:
    amount = parse_money(value)
    return amount if amount is not None else ZERO


def assign_cashup_fields(parsed: dict, staff_rows, terminal_ids: list[str]) -> dict:
    """Map notebook JSON onto staff cash-up rows and card-machine batches."""
    known = {str(tid) for tid in terminal_ids}
    rows = []
    unmatched = []
    for outlet in parsed.get('outlets') or []:
        name = str(outlet.get('name') or '').strip()
        staff = match_staff(name, staff_rows)
        cash_scr = _money_or_zero(outlet.get('cash_scr'))
        cash_usd = _money_or_zero(outlet.get('cash_usd'))
        cash_eur = _money_or_zero(outlet.get('cash_eur'))
        credit_card = _money_or_zero(outlet.get('credit_card'))
        credit_sale = _money_or_zero(outlet.get('credit_sale'))
        cash_total = _money_or_zero(outlet.get('cash_total_scr'))
        if cash_eur == ZERO and cash_total > cash_scr + cash_usd:
            inferred = (cash_total - cash_scr).quantize(MONEY)
            if inferred > ZERO and (inferred / EUR_TO_SCR).quantize(MONEY) * EUR_TO_SCR == inferred:
                cash_eur = (inferred / EUR_TO_SCR).quantize(MONEY)
        turnover = parse_money(outlet.get('turnover'))
        if turnover is None or turnover == ZERO:
            turnover = (
                cash_scr + (cash_eur * EUR_TO_SCR) + (cash_usd * USD_TO_SCR)
                + credit_card + credit_sale
            )
            if cash_total > ZERO:
                turnover = cash_total + credit_card + credit_sale
        row = {
            'outlet': name,
            'staff_id': staff.id if staff is not None else None,
            'staff_name': staff.name if staff is not None else None,
            'turnover': turnover.quantize(MONEY),
            'cash_scr': cash_scr,
            'cash_usd': cash_usd,
            'cash_eur': cash_eur,
            'credit_card': credit_card,
            'credit_sale': credit_sale,
            'included_tips': _money_or_zero(outlet.get('included_tips')),
        }
        if staff is None:
            unmatched.append(name or '(unnamed)')
        rows.append(row)

    batches = {}
    unknown_terminals = []
    for terminal in parsed.get('terminals') or []:
        terminal_id = re.sub(r'\D', '', str(terminal.get('id') or ''))
        amounts = terminal.get('amounts') or []
        total = ZERO
        for amount in amounts:
            part = parse_money(amount)
            if part is not None:
                total += part
        if total == ZERO:
            continue
        if terminal_id in known:
            batches[terminal_id] = batches.get(terminal_id, ZERO) + total
        else:
            unknown_terminals.append({'id': terminal_id, 'total': total})

    return {
        'date': parse_date(parsed.get('date')),
        'rows': rows,
        'batches': batches,
        'unmatched': unmatched,
        'unknown_terminals': unknown_terminals,
        'notes': str(parsed.get('notes') or '').strip(),
    }
