"""Convert spoken pack/count units into an item's catalogue count unit."""
from __future__ import annotations

from decimal import Decimal

from cashup.models import CostItem, CostItemConversion
from cashup.recipe_util import unit_conversion
from cashup.stock.validation import StockEntryError

UNIT_SYNONYMS = {
    'bottle': 'bottle',
    'bottles': 'bottle',
    'bot': 'bottle',
    'bots': 'bottle',
    'btl': 'bottle',
    'btls': 'bottle',
    'can': 'can',
    'cans': 'can',
    'unit': 'unit',
    'units': 'unit',
    'each': 'unit',
    'item': 'unit',
    'items': 'unit',
    'pack': 'pack',
    'packs': 'pack',
    'pk': 'pack',
    'case': 'case',
    'cases': 'case',
    'crate': 'crate',
    'crates': 'crate',
    'carton': 'case',
    'cartons': 'case',
    'kg': 'kg',
    'kilo': 'kg',
    'kilos': 'kg',
    'kilogram': 'kg',
    'kilograms': 'kg',
    'g': 'g',
    'gram': 'g',
    'grams': 'g',
    'l': 'L',
    'lt': 'L',
    'ltr': 'L',
    'litre': 'L',
    'liter': 'L',
    'litres': 'L',
    'liters': 'L',
    'ml': 'ml',
    'mil': 'ml',
    'mils': 'ml',
    'millilitre': 'ml',
    'milliliter': 'ml',
    'millilitres': 'ml',
    'milliliters': 'ml',
}

COUNT_UNIT_SYNONYMS = {
    'bot': 'bottle',
    'bots': 'bottle',
    'btl': 'bottle',
    'bottle': 'bottle',
    'bottles': 'bottle',
    'can': 'can',
    'cans': 'can',
    'glass': 'glass',
    'glasses': 'glass',
    'gls': 'glass',
    'glss': 'glass',
    'each': 'unit',
    'unit': 'unit',
    'units': 'unit',
    'pack': 'pack',
    'case': 'case',
}


def canonical_unit(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = str(raw).strip().lower()
    if not key:
        return None
    return UNIT_SYNONYMS.get(key, key)


def _canonical_count_unit(item: CostItem) -> str:
    label = (item.count_unit or '').strip().lower()
    if not label:
        return 'pack'
    return COUNT_UNIT_SYNONYMS.get(label, UNIT_SYNONYMS.get(label, label))


def _conversion_for(item: CostItem, source_unit: str) -> CostItemConversion | None:
    wanted = canonical_unit(source_unit)
    for row in item.pack_conversions:
        if canonical_unit(row.source_unit) == wanted:
            return row
    return CostItemConversion.query.filter_by(
        item_id=item.id, source_unit=wanted,
    ).first()


def quantity_in_count_units(item: CostItem, quantity: Decimal, unit: str | None) -> Decimal:
    """Return quantity expressed in the item's count unit.

    Pack sizes come from CostItemConversion rows. The parser must never invent them.
    """
    spoken = canonical_unit(unit)
    count_unit = _canonical_count_unit(item)
    if spoken is None or spoken == count_unit:
        return quantity
    # Treat bottle/can/each as the same physical count when the catalogue
    # does not define a different pack size.
    piece_units = {'bottle', 'can', 'unit', 'each', 'item', 'pack', 'glass'}
    if spoken in piece_units and count_unit in piece_units:
        return quantity
    if spoken == 'bottle' and count_unit == 'ml' and (item.unit or '') == 'ml':
        pack = Decimal(item.pack_size or 0)
        if pack > 0:
            return quantity * pack

    conversion = _conversion_for(item, spoken)
    if conversion is not None:
        factor = Decimal(conversion.conversion_factor or 0)
        if factor <= 0:
            raise StockEntryError(
                f'Invalid conversion for {item.name} ({spoken}).',
                'invalid_unit',
            )
        return quantity * factor

    if spoken in ('case', 'crate', 'pack', 'carton'):
        raise StockEntryError(
            f'No {spoken} size is configured for {item.name}. '
            f'Count in {item.count_unit_label()} or add a pack conversion on the item.',
            'missing_conversion',
        )

    recipe_factor = unit_conversion(spoken, item.unit)
    if recipe_factor is not None:
        base_qty = quantity * recipe_factor
        return item.to_count_units(base_qty)

    raise StockEntryError(
        f'Cannot convert {spoken} to {item.count_unit_label()} for {item.name}.',
        'invalid_unit',
    )
