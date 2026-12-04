"""Speech transcription and natural-language stock-entry parsing.

Transcription and interpretation are replaceable. Neither writes stock records.
Configure OpenAI with OPENAI_API_KEY. Leave it unset to keep manual counting
and the built-in phrase parser (no cloud transcription).
"""
from __future__ import annotations

import json
import os
import re
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib import error, request

from dotenv import dotenv_values, load_dotenv

from cashup.recipe_util import is_spirit_category
from cashup.stock.conversions import canonical_unit

OPENAI_TRANSCRIBE_URL = 'https://api.openai.com/v1/audio/transcriptions'
OPENAI_CHAT_URL = 'https://api.openai.com/v1/chat/completions'
MAX_AUDIO_BYTES = 8 * 1024 * 1024
ALLOWED_AUDIO_TYPES = {
    'audio/webm',
    'audio/wav',
    'audio/x-wav',
    'audio/mpeg',
    'audio/mp3',
    'audio/mp4',
    'audio/m4a',
    'audio/ogg',
    'audio/flac',
    'video/webm',
}

NUMBER_WORDS = {
    'zero': 0, 'oh': 0,
    'a': 1, 'an': 1, 'one': 1,
    'two': 2, 'three': 3, 'four': 4, 'five': 5,
    'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
    'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14, 'fifteen': 15,
    'sixteen': 16, 'seventeen': 17, 'eighteen': 18, 'nineteen': 19,
    'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50,
    'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90,
    'dozen': 12, 'half': Decimal('0.5'),
}

UNIT_WORDS = {
    'bottle', 'bottles', 'bot', 'bots', 'btl', 'btls',
    'can', 'cans',
    'unit', 'units', 'each', 'item', 'items',
    'pack', 'packs', 'pk',
    'case', 'cases', 'crate', 'crates', 'carton', 'cartons',
    'kg', 'kilo', 'kilos', 'kilogram', 'kilograms',
    'g', 'gram', 'grams',
    'l', 'lt', 'ltr', 'litre', 'liter', 'litres', 'liters',
    'ml', 'mil', 'mils', 'millilitre', 'milliliter', 'millilitres', 'milliliters',
}

# Count units that close a list item. Size words (ml, mil) stay part of the product name
# so "Coke 200 mil, 36 bottles" stays one line.
LIST_COUNT_UNITS = {
    'bottle', 'bottles', 'bot', 'bots', 'btl', 'btls',
    'can', 'cans',
    'unit', 'units', 'each', 'item', 'items',
    'pack', 'packs', 'pk',
    'case', 'cases', 'crate', 'crates', 'carton', 'cartons',
}
SIZE_IN_NAME = {
    'ml', 'mil', 'mils', 'cl', 'ltr', 'litre', 'liter', 'litres',
    'g', 'gram', 'grams', 'kg', 'kilo',
}

QTY_SOUNDALIKES = {
    'won': '1',
    'too': '2',
}

LIST_NICKNAMES = {
    'coke': 'coca cola',
    'coca': 'coca cola',
}

HEDGE_WORDS = {'about', 'around', 'roughly', 'approximately', 'maybe', 'something'}

STRIP_PREFIXES = (
    "i've got", 'i have got', 'i have', "i've", 'there are', 'there is',
    "we've got", 'we have', 'got', 'count', 'please count',
)
STRIP_LOCATION_TAILS = (
    ' in the fridge', ' in the freezer', ' in the store room', ' in the storeroom',
    ' in the bar', ' in the kitchen', ' at the bar', ' on the shelf',
)


class VoiceError(RuntimeError):
    def __init__(self, message: str, code: str = 'voice_error'):
        super().__init__(message)
        self.code = code


def _api_key() -> str:
    """Read the OpenAI key from .env even if a blank env var is already set."""
    env_path = Path(__file__).resolve().parents[2] / '.env'
    file_key = (dotenv_values(env_path, encoding='utf-8-sig').get('OPENAI_API_KEY') or '').strip()
    if file_key:
        os.environ['OPENAI_API_KEY'] = file_key
        return file_key
    load_dotenv(env_path, encoding='utf-8-sig', override=True)
    return (os.environ.get('OPENAI_API_KEY') or '').strip()


def voice_configured() -> bool:
    return bool(_api_key())


def validate_audio(file_storage) -> tuple[bytes, str, str]:
    if file_storage is None or not getattr(file_storage, 'filename', None):
        raise VoiceError('No audio was received.', 'no_audio')
    filename = file_storage.filename or 'recording.webm'
    content_type = (file_storage.mimetype or '').split(';')[0].strip().lower()
    data = file_storage.read()
    if not data:
        raise VoiceError('The recording was empty.', 'no_audio')
    if len(data) > MAX_AUDIO_BYTES:
        raise VoiceError('Recording is too large (max 8 MB).', 'audio_too_large')
    if content_type and content_type not in ALLOWED_AUDIO_TYPES:
        raise VoiceError('That audio format is not supported.', 'invalid_audio_type')
    return data, filename, content_type or 'audio/webm'


STOCK_TRANSCRIBE_PROMPT = (
    'Hospitality stock take. Keep every product name and every number. '
    'Put a comma between items. Example: Coca Cola 1, Tonic Water 2, Ginger Ale 3.'
)
ITEM_TRANSCRIBE_PROMPT = (
    'New inventory item. Keep the product name, category, unit of measure, cost, and sale value. '
    'Example: Smirnoff vodka, category rum, measured in millilitre, cost 10, sale value 20.'
)


def transcribe_audio(data: bytes, filename: str, content_type: str, prompt: str | None = None) -> str:
    api_key = _api_key()
    if not api_key:
        raise VoiceError(
            'Speech transcription is not configured. Set OPENAI_API_KEY, '
            'or type the count manually.',
            'not_configured',
        )
    model = os.environ.get('OPENAI_TRANSCRIBE_MODEL', 'whisper-1').strip() or 'whisper-1'
    fields = {
        'model': model,
        'language': os.environ.get('OPENAI_TRANSCRIBE_LANGUAGE', 'en'),
        'prompt': prompt or STOCK_TRANSCRIBE_PROMPT,
    }
    files = {'file': (filename, data, content_type)}
    body, content_type_header = _encode_multipart(fields, files)
    req = request.Request(
        OPENAI_TRANSCRIBE_URL,
        data=body,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': content_type_header,
        },
        method='POST',
    )
    payload = _openai_json(req)
    text = (payload.get('text') or '').strip()
    if not text:
        raise VoiceError('Could not hear any words. Please try again.', 'empty_transcript')
    return text


def parse_transcript(text: str, catalogue: list[str] | None = None) -> dict:
    """Return structured items. Uses a local parser; optionally refines with an LLM."""
    transcript = (text or '').strip()
    if not transcript:
        return {
            'items': [],
            'requires_clarification': True,
            'clarification_reason': 'Nothing was transcribed.',
            'parser': 'none',
        }
    local = _parse_local(transcript, catalogue)
    # Keep every spoken product. The LLM must not collapse a list into one item.
    if not local['requires_clarification'] or len(local.get('items') or []) >= 2:
        return local
    if voice_configured() and catalogue is not None:
        try:
            remote = _parse_with_llm(transcript, catalogue)
            remote['parser'] = 'openai'
            return _validate_parser_payload(remote)
        except VoiceError:
            return local
    return local


def _parse_local(text: str, catalogue: list[str] | None = None) -> dict:
    cleaned = _clean_utterance(text)
    if not cleaned:
        return _clarify('Could not understand that count.')
    tokens = [tok for tok in cleaned.replace(',', ' ').split() if tok]
    listed = _parse_catalogue_list(cleaned, catalogue or [])
    starts_with_qty = bool(tokens and _list_qty_at(tokens, 0)[0] is not None)
    if listed and len(listed) >= 2 and not starts_with_qty:
        return _items_result(listed)
    clauses = _split_clauses(cleaned)
    items = []
    last_product = None
    hedges = any(word in cleaned.split() for word in HEDGE_WORDS)
    for clause in clauses:
        parsed = _parse_clause(clause, last_product)
        if parsed.get('product_name'):
            last_product = parsed['product_name']
        items.append(parsed)
    incomplete = [
        item for item in items
        if not item.get('product_name') or item.get('quantity') is None
    ]
    if hedges:
        return {
            'items': items,
            'requires_clarification': True,
            'clarification_reason': 'That count sounded approximate. Please give an exact number.',
            'parser': 'local',
        }
    runs = _split_name_qty_runs(cleaned)
    if runs and len(runs) > len(items):
        items = [_parse_clause(clause, None) for clause in runs]
        incomplete = [
            item for item in items
            if not item.get('product_name') or item.get('quantity') is None
        ]
    if not items or incomplete:
        reason = 'Need a product and a quantity.'
        if any(not item.get('product_name') for item in items):
            reason = 'Which product was that?'
        elif any(item.get('quantity') is None for item in items):
            reason = 'How many?'
        return {
            'items': items,
            'requires_clarification': True,
            'clarification_reason': reason,
            'parser': 'local',
        }
    return _items_result(items)


def _items_result(items: list[dict]) -> dict:
    incomplete = [
        item for item in items
        if not item.get('product_name') or item.get('quantity') is None
    ]
    if incomplete:
        reason = 'How many?' if any(item.get('product_name') for item in items) else 'Need a product and a quantity.'
        return {
            'items': items,
            'requires_clarification': True,
            'clarification_reason': reason,
            'parser': 'local',
        }
    return {
        'items': items,
        'requires_clarification': False,
        'clarification_reason': None,
        'parser': 'local',
    }


def _clean_utterance(text: str) -> str:
    value = text.lower().replace('-', ' ')
    # Whisper often uses "Coca-Cola 10. Soda Water 10." instead of commas.
    value = re.sub(r'(?<=\d)\s*\.(?=\s|$)', ' , ', value)
    value = ' '.join(value.replace(',', ' , ').split()).strip(' .,!')
    tokens = [QTY_SOUNDALIKES.get(tok, tok) for tok in value.split()]
    value = ' '.join(tokens)
    for prefix in STRIP_PREFIXES:
        if value.startswith(prefix + ' '):
            value = value[len(prefix) + 1:]
            break
    for tail in STRIP_LOCATION_TAILS:
        if value.endswith(tail):
            value = value[: -len(tail)].strip()
    value = value.replace('loose bottles', 'bottles').replace('loose bottle', 'bottle')
    return value.strip(' .,!')


def _catalogue_search_names(catalogue: list[str]) -> list[str]:
    names = []
    seen = set()
    for raw in list(catalogue) + list(LIST_NICKNAMES.keys()) + list(LIST_NICKNAMES.values()):
        name = ' '.join((raw or '').lower().replace('-', ' ').split())
        if len(name) < 3 or name in seen:
            continue
        seen.add(name)
        names.append(name)
    names.sort(key=len, reverse=True)
    return names


def _find_name_spans(text: str, names: list[str]) -> list[tuple[int, int, str]]:
    occupied = [False] * len(text)
    spans: list[tuple[int, int, str]] = []
    for name in names:
        start = 0
        while True:
            idx = text.find(name, start)
            if idx < 0:
                break
            end = idx + len(name)
            start = idx + 1
            if idx > 0 and text[idx - 1].isalnum():
                continue
            if end < len(text) and text[end].isalnum():
                continue
            if any(occupied[idx:end]):
                continue
            for pos in range(idx, end):
                occupied[pos] = True
            spans.append((idx, end, text[idx:end]))
    spans.sort()
    return spans


def _qty_from_gap(gap: str) -> tuple[Decimal | None, str | None]:
    tokens = [tok for tok in gap.replace(',', ' ').split() if tok]
    i = 0
    while i < len(tokens):
        qty, consumed = _list_qty_at(tokens, i)
        after = tokens[i + consumed] if qty is not None and i + consumed < len(tokens) else ''
        if qty is not None and consumed and after in SIZE_IN_NAME:
            i += consumed + 1
            continue
        break
    rest = tokens[i:]
    if not rest:
        return None, None
    qty, consumed = _take_quantity(rest)
    if qty is not None:
        unit = None
        after = rest[consumed:]
        if after and after[0] in LIST_COUNT_UNITS:
            unit = canonical_unit(after[0])
        return qty, unit
    if len(rest) >= 2 and rest[-1] in LIST_COUNT_UNITS:
        qty, consumed = _take_quantity(rest[-2:])
        if qty is not None:
            return qty, canonical_unit(rest[-1])
    qty, consumed = _take_quantity(rest[-1:])
    return (qty, None) if qty is not None else (None, None)


def _parse_catalogue_list(text: str, catalogue: list[str]) -> list[dict] | None:
    """Split a spoken list using known product names when commas are missing."""
    names = _catalogue_search_names(catalogue)
    if not names:
        return None
    spans = _find_name_spans(text, names)
    if len(spans) < 2:
        return None
    items = []
    for index, (start, end, name) in enumerate(spans):
        gap_end = spans[index + 1][0] if index + 1 < len(spans) else len(text)
        qty, unit = _qty_from_gap(text[end:gap_end])
        items.append({
            'product_name': _tidy_product(name),
            'quantity': _num(qty) if qty is not None else None,
            'unit': unit,
        })
    return items


def _token_is_quantity(token: str) -> bool:
    token = token.replace(',', '')
    if token in ('zero', 'oh', 'a', 'an', 'half'):
        return False
    if token in NUMBER_WORDS or token == 'hundred':
        return True
    return _is_numeric_token(token)


def _ends_with_count(segment: str) -> bool:
    """True when a list chunk already has a stock quantity (not a size like 200 mil)."""
    tokens = [tok for tok in segment.replace(',', ' ').split() if tok]
    if not tokens:
        return False
    if _token_is_quantity(tokens[-1]):
        return True
    if len(tokens) >= 2 and tokens[-1] in LIST_COUNT_UNITS and _token_is_quantity(tokens[-2]):
        return True
    return False


def _split_and_clauses(text: str) -> list[str]:
    protected = (
        text.replace('and a half', '__AND_A_HALF__')
            .replace('and one half', '__AND_A_HALF__')
    )
    parts = []
    for chunk in protected.split(' and '):
        chunk = chunk.replace('__AND_A_HALF__', 'and a half').strip(' .')
        if chunk:
            parts.append(chunk)
    return parts or [text]


def _list_qty_at(tokens: list[str], index: int) -> tuple[Decimal | None, int]:
    if index >= len(tokens) or tokens[index] in ('zero', 'oh', 'a', 'an'):
        return None, 0
    return _take_quantity(tokens[index:])


def _split_name_qty_runs(text: str) -> list[str] | None:
    """Split 'Ginger Ale 1 Tonic Water 2' into one clause per product+qty.

    Used when speech omits commas. Ignored if the phrase starts with a quantity
    ('six bottles of X') so older phrasing still uses the and-splitter.
    """
    tokens = [tok for tok in text.replace(',', ' ').split() if tok and tok != 'and']
    if not tokens:
        return None
    first_qty, _ = _list_qty_at(tokens, 0)
    if first_qty is not None:
        return None
    runs: list[str] = []
    i = 0
    while i < len(tokens):
        name: list[str] = []
        while i < len(tokens):
            qty, consumed = _list_qty_at(tokens, i)
            if qty is not None and consumed:
                after = tokens[i + consumed] if i + consumed < len(tokens) else ''
                if after in SIZE_IN_NAME:
                    name.extend(tokens[i:i + consumed + 1])
                    i += consumed + 1
                    continue
                break
            name.append(tokens[i])
            i += 1
        else:
            return None
        qty, consumed = _list_qty_at(tokens, i)
        if qty is None or not name:
            return None
        i += consumed
        unit = ''
        if i < len(tokens) and tokens[i] in LIST_COUNT_UNITS:
            unit = tokens[i]
            i += 1
        chunk = ' '.join(name + [str(_num(qty))] + ([unit] if unit else []))
        runs.append(chunk)
    return runs if len(runs) >= 2 else None


def _split_clauses(text: str) -> list[str]:
    comma_parts = [part.strip(' .') for part in text.split(',') if part.strip(' .')]
    merged: list[str] = []
    buf = ''
    for part in comma_parts:
        buf = f'{buf} {part}'.strip() if buf else part
        if _ends_with_count(buf):
            merged.append(buf)
            buf = ''
    if buf:
        merged.append(buf)
    clauses: list[str] = []
    for part in (merged or [text]):
        clauses.extend(_split_and_clauses(part))
    expanded: list[str] = []
    for part in clauses:
        runs = _split_name_qty_runs(part)
        if runs:
            expanded.extend(runs)
        else:
            expanded.append(part)
    return expanded or [text]


def _parse_clause(clause: str, inherit_product: str | None) -> dict:
    tokens = [tok for tok in clause.replace(',', ' ').split() if tok]
    qty, qty_len = _take_quantity(tokens)
    unit = None
    rest = tokens
    if qty is not None:
        rest = tokens[qty_len:]
        if rest and rest[0] in UNIT_WORDS:
            unit = canonical_unit(rest[0])
            rest = rest[1:]
        elif rest and rest[-1] in UNIT_WORDS:
            unit = canonical_unit(rest[-1])
            rest = rest[:-1]
        if rest[:1] == ['of']:
            rest = rest[1:]
        product = _tidy_product(' '.join(rest))
        if not product:
            product = inherit_product
        return {'product_name': product, 'quantity': _num(qty), 'unit': unit}

    product_tokens, qty, unit = _split_product_then_qty(tokens)
    product = _tidy_product(' '.join(product_tokens)) or inherit_product
    return {'product_name': product, 'quantity': _num(qty) if qty is not None else None, 'unit': unit}


def _split_product_then_qty(tokens: list[str]) -> tuple[list[str], Decimal | None, str | None]:
    for i in range(len(tokens)):
        qty, consumed = _take_quantity(tokens[i:])
        if qty is None:
            continue
        after = tokens[i + consumed:]
        unit = None
        if after and after[0] in UNIT_WORDS:
            unit = canonical_unit(after[0])
            after = after[1:]
        if after and after != ['of']:
            continue
        return tokens[:i], qty, unit
    if tokens and tokens[-1] in UNIT_WORDS:
        unit = canonical_unit(tokens[-1])
        product, qty = _product_and_trailing_qty(tokens[:-1])
        return product, qty, unit
    product, qty = _product_and_trailing_qty(tokens)
    return product, qty, None


def _product_and_trailing_qty(tokens: list[str]) -> tuple[list[str], Decimal | None]:
    if not tokens:
        return [], None
    qty, consumed = _take_quantity(tokens)
    if qty is not None and consumed == len(tokens):
        return [], qty
    for i in range(len(tokens) - 1, -1, -1):
        qty, consumed = _take_quantity(tokens[i:])
        if qty is not None and i + consumed == len(tokens):
            return tokens[:i], qty
    return tokens, None


def _fraction_tail(tokens: list[str]) -> tuple[Decimal, int]:
    if not tokens:
        return Decimal(0), 0
    if tokens[0] == 'and' and len(tokens) >= 3 and tokens[1] in ('a', 'one') and tokens[2] == 'half':
        return Decimal('0.5'), 3
    if tokens[0] == 'and' and len(tokens) >= 2 and tokens[1] == 'half':
        return Decimal('0.5'), 2
    if tokens[0] == 'half':
        return Decimal('0.5'), 1
    return Decimal(0), 0


def _take_quantity(tokens: list[str]) -> tuple[Decimal | None, int]:
    if not tokens:
        return None, 0
    first = tokens[0].replace(',', '').strip('.,')
    if _is_numeric_token(first):
        extra, extra_n = _fraction_tail(tokens[1:])
        return Decimal(first) + extra, 1 + extra_n

    if tokens[0] in ('a', 'an'):
        if len(tokens) > 1 and tokens[1] == 'dozen':
            return Decimal(12), 2
        if len(tokens) > 1 and tokens[1] == 'half':
            return Decimal('0.5'), 2
        if len(tokens) > 1 and tokens[1] in UNIT_WORDS:
            return Decimal(1), 1
        return None, 0
    if tokens[0] == 'half':
        return Decimal('0.5'), 1
    if tokens[0] not in NUMBER_WORDS and tokens[0] != 'hundred':
        return None, 0

    value = Decimal(0)
    i = 0
    while i < len(tokens):
        word = tokens[i]
        if word == 'and':
            extra, extra_n = _fraction_tail(tokens[i:])
            if extra_n:
                return value + extra, i + extra_n
            if i + 1 < len(tokens) and tokens[i + 1] in NUMBER_WORDS:
                i += 1
                continue
            break
        if word == 'hundred':
            value = (value or Decimal(1)) * 100
            i += 1
            continue
        if word not in NUMBER_WORDS:
            break
        part = Decimal(str(NUMBER_WORDS[word]))
        value += part
        i += 1
        if part < 20 and part != Decimal('0.5'):
            extra, extra_n = _fraction_tail(tokens[i:])
            return value + extra, i + extra_n
    extra, extra_n = _fraction_tail(tokens[i:])
    if i == 0:
        return None, 0
    return value + extra, i + extra_n


def _is_numeric_token(token: str) -> bool:
    try:
        Decimal(token.strip('.,'))
        return True
    except (InvalidOperation, ValueError):
        return False


def _num(value: Decimal | None) -> float | None:
    if value is None:
        return None
    as_int = value.to_integral_value()
    if as_int == value:
        return int(as_int)
    return float(value)


def _tidy_product(name: str) -> str | None:
    value = ' '.join(name.replace("gordon's", "gordon's").split()).strip(' ,.')
    if not value:
        return None
    # Restore simple title case except known short words
    small = {'of', 'the', 'and', 'a', 'an'}
    parts = []
    for i, word in enumerate(value.split()):
        if i and word in small:
            parts.append(word)
        else:
            parts.append(word[:1].upper() + word[1:] if word else word)
    return ' '.join(parts)


def _clarify(reason: str) -> dict:
    return {
        'items': [],
        'requires_clarification': True,
        'clarification_reason': reason,
        'parser': 'local',
    }


def _parse_with_llm(transcript: str, catalogue: list[str]) -> dict:
    api_key = os.environ.get('OPENAI_API_KEY', '').strip()
    model = os.environ.get('OPENAI_PARSE_MODEL', 'gpt-4o-mini').strip() or 'gpt-4o-mini'
    names = catalogue[:400]
    system = (
        "Extract stock-take counts from the user's spoken sentence. "
        'Return JSON only with keys items, requires_clarification, clarification_reason. '
        'Each item has product_name, quantity (number), unit (string or null). '
        'If the user named two or more products, return one items entry per product. '
        'Never merge two products into a single item. '
        'Do not invent quantities, products, or pack sizes. '
        'If unsure, set requires_clarification true and explain why. '
        'Known catalogue names (hints only): ' + ', '.join(names)
    )
    payload = json.dumps({
        'model': model,
        'temperature': 0,
        'response_format': {'type': 'json_object'},
        'messages': [
            {'role': 'system', 'content': system},
            {'role': 'user', 'content': transcript},
        ],
    }).encode('utf-8')
    req = request.Request(
        OPENAI_CHAT_URL,
        data=payload,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    data = _openai_json(req)
    try:
        content = data['choices'][0]['message']['content']
        parsed = json.loads(content)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise VoiceError('The language model returned an invalid response.', 'bad_ai') from exc
    return parsed


def _validate_parser_payload(payload) -> dict:
    if not isinstance(payload, dict):
        raise VoiceError('The language model returned an invalid response.', 'bad_ai')
    raw_items = payload.get('items')
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise VoiceError('The language model returned an invalid response.', 'bad_ai')
    items = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        qty = raw.get('quantity')
        try:
            quantity = None if qty in (None, '') else _num(Decimal(str(qty)))
        except (InvalidOperation, ValueError):
            quantity = None
        unit = raw.get('unit')
        items.append({
            'product_name': (raw.get('product_name') or '').strip() or None,
            'quantity': quantity,
            'unit': canonical_unit(unit) if unit else None,
        })
    requires = bool(payload.get('requires_clarification'))
    reason = payload.get('clarification_reason')
    if reason is not None:
        reason = str(reason)
    if not items:
        requires = True
        reason = reason or 'Could not extract a product and quantity.'
    return {
        'items': items,
        'requires_clarification': requires,
        'clarification_reason': reason,
        'parser': payload.get('parser') or 'openai',
    }


def _openai_json(req: request.Request) -> dict:
    try:
        with request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode('utf-8')
    except error.HTTPError as exc:
        exc.read()
        raise VoiceError(
            'Voice service failed. Please try again or enter the stock manually.',
            'provider_error',
        ) from exc
    except error.URLError as exc:
        raise VoiceError(
            'Voice service is unavailable. Enter the stock manually.',
            'provider_error',
        ) from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise VoiceError('Voice service returned invalid data.', 'provider_error') from exc


ITEM_UNIT_WORDS = {
    'millilitre': 'ml', 'millilitres': 'ml', 'milliliter': 'ml', 'milliliters': 'ml',
    'mil': 'ml', 'mils': 'ml', 'ml': 'ml',
    'litre': 'L', 'liter': 'L', 'litres': 'L', 'liters': 'L', 'ltr': 'L', 'l': 'L',
    'gram': 'g', 'grams': 'g', 'g': 'g',
    'kilogram': 'kg', 'kilograms': 'kg', 'kilo': 'kg', 'kilos': 'kg', 'kg': 'kg',
    'each': 'each', 'unit': 'each', 'units': 'each', 'item': 'each', 'items': 'each',
    'portion': 'portion', 'portions': 'portion',
    'bottle': 'ml', 'bottles': 'ml',
    'ounce': 'oz', 'ounces': 'oz', 'oz': 'oz',
    'pound': 'lb', 'pounds': 'lb', 'lb': 'lb',
    'teaspoon': 'tsp', 'teaspoons': 'tsp', 'tsp': 'tsp',
    'tablespoon': 'tbsp', 'tablespoons': 'tbsp', 'tbsp': 'tbsp',
    'cup': 'cup', 'cups': 'cup',
}

_ITEM_MONEY = (
    r'(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|'
    r'eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|'
    r'nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)'
)
_SALE_RE = re.compile(
    r'(?:sale(?:\s+value|\s+price)?|selling(?:\s+price)?|sells?\s+for|selling\s+for|'
    r'retail(?:\s+price)?|sell(?:\s+value|\s+price)?)\s*'
    r'(?:is|of|at|:)?\s*' + _ITEM_MONEY,
    re.I,
)
_COST_RE = re.compile(
    r'(?:cost(?:\s+price|\s+of\s+pack)?|pack\s+cost|costs?)\s*(?:is|of|at|:)?\s*'
    + _ITEM_MONEY,
    re.I,
)
_MEASURE_RE = re.compile(
    r'(?:measured\s+in|measured\s+as|unit(?:s)?(?:\s+of)?|in)\s+'
    r'(millilitres?|milliliters?|mils?|ml|litres?|liters?|ltr|l|'
    r'grams?|g|kilograms?|kilos?|kg|each|units?|items?|portions?|'
    r'bottles?|ounces?|oz|pounds?|lb|teaspoons?|tsp|tablespoons?|tbsp|cups?)',
    re.I,
)
_PACK_RE = re.compile(
    r'(\d+(?:\.\d+)?)\s*(ml|millilitres?|milliliters?|mils?|l|litres?|liters?|'
    r'g|grams?|kg|kilos?)\b',
    re.I,
)
_CATEGORY_RE = re.compile(
    r'\b(?:categor(?:y|ies)|cat)\s*(?:is|of|:)?\s*'
    r'(.+?)(?=\s+(?:cost|sale|sell|measured|unit|pack|in)\b|$)',
    re.I,
)
_KNOWN_CATEGORIES = (
    'Spirits', 'Liqueurs', 'Wine', 'Sparkling Wine', 'Beer', 'Cider', 'Soft Drinks',
    'Water', 'Juices', 'Mixers', 'Coffee & Tea', 'Meat', 'Poultry', 'Seafood',
    'Vegetables', 'Fruit', 'Herbs', 'Spices', 'Dairy & Eggs', 'Long Life',
    'Dry Goods', 'Sauces & Condiments', 'Oils & Vinegars', 'Bakery', 'Desserts',
    'Frozen', 'Packaging', 'Cleaning',
    'Rum', 'Vodka', 'Gin', 'Whisky', 'Whiskey', 'Tequila', 'Brandy', 'Cognac',
)


def _canonical_category(raw: str | None) -> str | None:
    text = ' '.join((raw or '').strip(' ,.:-').split())
    if not text:
        return None
    key = text.lower()
    for cat in _KNOWN_CATEGORIES:
        if cat.lower() == key:
            return cat
    for cat in _KNOWN_CATEGORIES:
        if key in cat.lower() or cat.lower().startswith(key):
            return cat
    return _tidy_product(text)


def _money(value: str | None) -> float | None:
    if value in (None, ''):
        return None
    key = str(value).strip().lower()
    if key in NUMBER_WORDS and key not in ('a', 'an', 'half'):
        return _num(Decimal(str(NUMBER_WORDS[key])))
    try:
        return _num(Decimal(key))
    except (InvalidOperation, ValueError, TypeError):
        return None


def parse_item_transcript(text: str) -> dict:
    """Parse a spoken new-item description into form fields. Does not save."""
    raw = (text or '').strip()
    if not raw:
        return {
            'name': None,
            'unit': None,
            'pack_size': None,
            'cost_price': None,
            'sale_price': None,
            'category': None,
            'requires_clarification': True,
            'message': 'Could not hear the item details.',
        }
    working = ' '.join(raw.replace(',', ' ').replace(':', ' ').split())
    sale = None
    cost = None
    unit = None
    pack_size = None
    category = None

    cat_match = _CATEGORY_RE.search(working)
    if cat_match:
        category = _canonical_category(cat_match.group(1))
        working = (working[:cat_match.start()] + ' ' + working[cat_match.end():]).strip()

    sale_match = _SALE_RE.search(working)
    if sale_match:
        sale = _money(sale_match.group(1))
        working = (working[:sale_match.start()] + ' ' + working[sale_match.end():]).strip()

    cost_match = _COST_RE.search(working)
    if cost_match:
        cost = _money(cost_match.group(1))
        working = (working[:cost_match.start()] + ' ' + working[cost_match.end():]).strip()

    measure_match = _MEASURE_RE.search(working)
    if measure_match:
        unit = ITEM_UNIT_WORDS.get(measure_match.group(1).lower())
        working = (working[:measure_match.start()] + ' ' + working[measure_match.end():]).strip()

    pack_match = _PACK_RE.search(working)
    if pack_match:
        pack_size = _money(pack_match.group(1))
        pack_unit = ITEM_UNIT_WORDS.get(pack_match.group(2).lower())
        if pack_unit and not unit:
            unit = pack_unit
        working = (working[:pack_match.start()] + ' ' + working[pack_match.end():]).strip()

    name = _tidy_product(re.sub(r'\b(please|add|new item|create|item)\b', ' ', working, flags=re.I))
    if name:
        name = name.strip(' ,.-')

    missing = []
    if not name:
        missing.append('item name')
    if not unit:
        missing.append('unit of measure')
    if cost is None:
        missing.append('cost')
    return {
        'name': name,
        'unit': unit,
        'pack_size': pack_size,
        'cost_price': cost,
        'sale_price': sale,
        'category': category,
        'count_unit': 'ml' if is_spirit_category(category) else ('Bot' if unit == 'ml' else None),
        'requires_clarification': bool(missing),
        'message': ('Need ' + ', '.join(missing) + '.') if missing else None,
    }


def _encode_multipart(fields: dict[str, str], files: dict) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.append(f'--{boundary}\r\n'.encode())
        chunks.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode())
        chunks.append(str(value).encode('utf-8') + b'\r\n')
    for key, (filename, data, content_type) in files.items():
        chunks.append(f'--{boundary}\r\n'.encode())
        chunks.append(
            f'Content-Disposition: form-data; name="{key}"; filename="{filename}"\r\n'.encode()
        )
        chunks.append(f'Content-Type: {content_type}\r\n\r\n'.encode())
        chunks.append(data + b'\r\n')
    chunks.append(f'--{boundary}--\r\n'.encode())
    return b''.join(chunks), f'multipart/form-data; boundary={boundary}'
