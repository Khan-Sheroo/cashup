"""Stock entry processing shared by manual and voice input."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from cashup import db
from cashup.models import StockTakeLine
from cashup.stock.conversions import quantity_in_count_units
from cashup.stock.product_matching import match_product
from cashup.stock.validation import (
    StockEntryError,
    parse_duplicate_action,
    parse_input_method,
    parse_quantity,
    require_open_stock_take,
    require_product,
)
from cashup.stock.voice import parse_transcript, transcribe_audio, validate_audio, voice_configured


def add_stock_entry(
    stock_take_id,
    product_id,
    quantity,
    unit=None,
    input_method='manual',
    transcription=None,
    duplicate_action=None,
) -> dict:
    take = require_open_stock_take(stock_take_id)
    try:
        product_id = int(product_id)
    except (TypeError, ValueError) as exc:
        raise StockEntryError('Product not found.', 'invalid_product') from exc
    item = require_product(product_id)
    qty = parse_quantity(quantity)
    method = parse_input_method(input_method)
    action = parse_duplicate_action(duplicate_action)
    counted = quantity_in_count_units(item, qty, unit)

    existing = StockTakeLine.query.filter_by(
        stock_take_id=take.id, item_id=item.id,
    ).first()
    if existing is not None and action is None:
        return {
            'success': False,
            'duplicate': True,
            'message': f'{item.name} is already counted at {existing.counted} '
                       f'{item.count_unit_label()}. Add to that total or replace it.',
            'entry': _line_dict(existing),
            'incoming_counted': float(counted),
        }

    if existing is None:
        existing = StockTakeLine(stock_take_id=take.id, item_id=item.id, counted=Decimal(0))
        db.session.add(existing)

    if action == 'add':
        existing.counted = Decimal(existing.counted or 0) + counted
    else:
        existing.counted = counted
    existing.input_method = method
    if transcription:
        existing.transcription = transcription[:2000]
    existing.updated_at = datetime.utcnow()
    db.session.commit()
    return {
        'success': True,
        'duplicate': False,
        'message': None,
        'entry': _line_dict(existing),
    }


def update_stock_entry(entry_id, quantity=None, product_id=None, unit=None) -> dict:
    line = StockTakeLine.query.get(entry_id)
    if line is None:
        raise StockEntryError('Entry not found.', 'not_found')
    require_open_stock_take(line.stock_take_id)
    item = line.item
    if product_id is not None and int(product_id) != line.item_id:
        item = require_product(product_id)
        clash = StockTakeLine.query.filter_by(
            stock_take_id=line.stock_take_id, item_id=item.id,
        ).filter(StockTakeLine.id != line.id).first()
        if clash is not None:
            raise StockEntryError(
                f'{item.name} is already on this stock take.',
                'duplicate',
            )
        line.item_id = item.id
    if quantity is not None:
        qty = parse_quantity(quantity)
        line.counted = quantity_in_count_units(item, qty, unit)
    line.updated_at = datetime.utcnow()
    db.session.commit()
    return {'success': True, 'entry': _line_dict(line)}


def delete_stock_entry(entry_id) -> dict:
    line = StockTakeLine.query.get(entry_id)
    if line is None:
        raise StockEntryError('Entry not found.', 'not_found')
    require_open_stock_take(line.stock_take_id)
    db.session.delete(line)
    db.session.commit()
    return {'success': True, 'message': 'Entry removed.'}


def process_voice(stock_take_id, audio_file=None, transcript=None) -> dict:
    require_open_stock_take(stock_take_id)
    text = (transcript or '').strip()
    if not text:
        if audio_file is None:
            return {
                'success': False,
                'items': [],
                'requires_confirmation': False,
                'message': 'Record audio or type what was counted.',
                'voice_configured': voice_configured(),
            }
        try:
            data, filename, content_type = validate_audio(audio_file)
            text = transcribe_audio(data, filename, content_type)
        except Exception as exc:
            from cashup.stock.voice import VoiceError
            if isinstance(exc, VoiceError):
                return {
                    'success': False,
                    'items': [],
                    'requires_confirmation': False,
                    'message': str(exc),
                    'voice_configured': voice_configured(),
                    'code': exc.code,
                }
            raise
    from cashup.stock.product_matching import catalogue_names
    parsed = parse_transcript(text, catalogue_names())
    items = []
    needs_confirm = bool(parsed.get('requires_clarification'))
    for raw in parsed.get('items') or []:
        match = match_product(raw.get('product_name'))
        row = {
            'product_name': raw.get('product_name'),
            'quantity': raw.get('quantity'),
            'unit': raw.get('unit'),
            **match.to_dict(),
        }
        if match.match_status != 'matched' or raw.get('quantity') is None:
            needs_confirm = True
        items.append(row)
    if len(items) > 1:
        needs_confirm = True
    message = parsed.get('clarification_reason')
    if needs_confirm and not message:
        if len(items) > 1:
            message = 'Select a product for each count, then save all.'
        else:
            message = 'Please select the correct product.' if items else 'Could not understand that count.'
    return {
        'success': True,
        'transcript': text,
        'items': items,
        'requires_confirmation': needs_confirm,
        'message': message,
        'parser': parsed.get('parser'),
        'voice_configured': voice_configured(),
    }


def entries_payload(take) -> list[dict]:
    lines = sorted(take.lines, key=lambda line: (line.updated_at or line.id), reverse=True)
    return [_line_dict(line) for line in lines]


def _line_dict(line: StockTakeLine) -> dict:
    item = line.item
    counted = Decimal(line.counted or 0)
    return {
        'id': line.id,
        'item_id': line.item_id,
        'name': item.name if item else '',
        'quantity': float(counted),
        'unit': item.count_unit_label() if item else '',
        'input_method': line.input_method or 'manual',
        'transcription': line.transcription or '',
        'updated_at': line.updated_at.isoformat() if line.updated_at else None,
    }
