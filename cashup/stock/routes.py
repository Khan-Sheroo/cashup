"""Voice stock-taking pages and JSON APIs, mounted next to inventory stock takes."""
from __future__ import annotations

from flask import Blueprint, jsonify, render_template, request

from cashup.models import CostItem, Location, StockTake
from cashup.stock.services import (
    add_stock_entry,
    delete_stock_entry,
    entries_payload,
    process_voice,
    update_stock_entry,
)
from cashup.stock.validation import StockEntryError
from cashup.stock.voice import voice_configured

stock_bp = Blueprint('voice_stock', __name__, url_prefix='/inventory')


def _json_error(exc: StockEntryError, status=400):
    code = getattr(exc, 'code', 'invalid')
    if code == 'not_found':
        status = 404
    if code == 'locked':
        status = 409
    return jsonify({'success': False, 'message': str(exc), 'code': code}), status


@stock_bp.route('/stocktakes/<int:take_id>/voice')
def voice_count(take_id):
    take = StockTake.query.get_or_404(take_id)
    items = CostItem.query.filter_by(active=True).order_by(CostItem.name).all()
    return render_template(
        'stock/voice_count.html',
        take=take,
        items=items,
        entries=entries_payload(take),
        voice_configured=voice_configured(),
        locked=take.status == 'confirmed',
    )


@stock_bp.route('/stocktakes/<int:take_id>/api/voice/parse', methods=['POST'])
def api_voice_parse(take_id):
    try:
        transcript = (request.form.get('transcript') or '').strip()
        if request.is_json:
            transcript = transcript or (request.json.get('transcript') or '').strip()
        audio = request.files.get('audio')
        result = process_voice(take_id, audio_file=audio, transcript=transcript or None)
        status = 200 if result.get('success') else 400
        return jsonify(result), status
    except StockEntryError as exc:
        return _json_error(exc)


@stock_bp.route('/stocktakes/<int:take_id>/api/entries', methods=['GET', 'POST'])
def api_entries(take_id):
    take = StockTake.query.get_or_404(take_id)
    if request.method == 'GET':
        return jsonify({'success': True, 'entries': entries_payload(take), 'status': take.status})
    payload = request.get_json(silent=True) or request.form
    try:
        result = add_stock_entry(
            take_id,
            payload.get('product_id') or payload.get('item_id'),
            payload.get('quantity'),
            unit=payload.get('unit'),
            input_method=payload.get('input_method') or 'manual',
            transcription=payload.get('transcription'),
            duplicate_action=payload.get('duplicate_action'),
        )
        result['entries'] = entries_payload(take)
        status = 200 if result.get('success') else 409
        return jsonify(result), status
    except StockEntryError as exc:
        return _json_error(exc)


@stock_bp.route('/stocktakes/api/entries/<int:entry_id>', methods=['PUT', 'PATCH'])
def api_update_entry(entry_id):
    payload = request.get_json(silent=True) or request.form
    try:
        result = update_stock_entry(
            entry_id,
            quantity=payload.get('quantity'),
            product_id=payload.get('product_id') or payload.get('item_id'),
            unit=payload.get('unit'),
        )
        return jsonify(result)
    except StockEntryError as exc:
        return _json_error(exc)


@stock_bp.route('/stocktakes/api/entries/<int:entry_id>', methods=['DELETE'])
def api_delete_entry(entry_id):
    try:
        return jsonify(delete_stock_entry(entry_id))
    except StockEntryError as exc:
        return _json_error(exc)


@stock_bp.route('/stocktakes/<int:take_id>/complete', methods=['POST'])
def complete_stocktake_alias(take_id):
    """JSON complete — delegates to the existing confirm flow's rules via services."""
    from cashup.inventory_routes import _confirm_stocktake
    from cashup import db

    take = StockTake.query.get_or_404(take_id)
    try:
        from cashup.stock.validation import require_open_stock_take
        require_open_stock_take(take.id)
    except StockEntryError as exc:
        return _json_error(exc)
    if not take.lines:
        return jsonify({'success': False, 'message': 'Enter at least one count before completing.'}), 400
    _confirm_stocktake(take)
    db.session.commit()
    return jsonify({'success': True, 'status': take.status})


@stock_bp.route('/locations.json')
def locations_json():
    return jsonify([
        {'id': loc.id, 'name': loc.name} for loc in Location.ordered()
    ])
