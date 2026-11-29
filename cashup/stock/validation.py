"""Backend validation for stock-take entries."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from cashup.models import CostItem, StockTake

ALLOWED_INPUT_METHODS = ('manual', 'voice', 'upload')
DUPLICATE_ACTIONS = ('add', 'replace')


class StockEntryError(ValueError):
    """Raised when a stock entry cannot be saved."""

    def __init__(self, message: str, code: str = 'invalid'):
        super().__init__(message)
        self.code = code


def require_open_stock_take(stock_take_id) -> StockTake:
    take = StockTake.query.get(stock_take_id)
    if take is None:
        raise StockEntryError('Stock take not found.', 'not_found')
    if take.status == 'confirmed':
        raise StockEntryError(
            'This stock take is confirmed and cannot be edited.',
            'locked',
        )
    return take


def require_product(product_id) -> CostItem:
    item = CostItem.query.get(product_id)
    if item is None:
        raise StockEntryError('Product not found.', 'invalid_product')
    if not item.active:
        raise StockEntryError('That product is inactive.', 'invalid_product')
    return item


def parse_quantity(raw) -> Decimal:
    if raw is None or raw == '':
        raise StockEntryError('Quantity is required.', 'invalid_quantity')
    try:
        quantity = Decimal(str(raw).strip().replace(',', ''))
    except (InvalidOperation, ValueError, TypeError, AttributeError) as exc:
        raise StockEntryError('Quantity must be a number.', 'invalid_quantity') from exc
    if quantity < 0:
        raise StockEntryError('Quantity cannot be negative.', 'invalid_quantity')
    return quantity


def parse_input_method(raw) -> str:
    method = (raw or 'manual').strip().lower()
    if method not in ALLOWED_INPUT_METHODS:
        raise StockEntryError('Invalid input method.', 'invalid')
    return method


def parse_duplicate_action(raw) -> str | None:
    if raw in (None, ''):
        return None
    action = str(raw).strip().lower()
    if action not in DUPLICATE_ACTIONS:
        raise StockEntryError('Choose add or replace for a duplicate count.', 'invalid')
    return action
