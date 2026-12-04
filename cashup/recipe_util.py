"""Helpers for recipe costing and gross margin."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


# Unit value → display label for item forms
COMMON_UNITS = (
    ('each', 'Each'),
    ('portion', 'Portion'),
    ('g', 'Gram (g)'),
    ('kg', 'Kilogram (kg)'),
    ('ml', 'Millilitre (ml)'),
    ('L', 'Litre (L)'),
    ('tsp', 'Teaspoon (tsp)'),
    ('tbsp', 'Tablespoon (tbsp)'),
    ('cup', 'Cup'),
    ('oz', 'Ounce (oz)'),
    ('lb', 'Pound (lb)'),
)

UNIT_VALUES = {value for value, _label in COMMON_UNITS}


def is_valid_unit(unit: str | None) -> bool:
    return (unit or '') in UNIT_VALUES


# Suggested stock categories (users can type their own too)
DEFAULT_CATEGORIES = (
    'Spirits', 'Liqueurs', 'Wine', 'Sparkling Wine', 'Beer', 'Cider', 'Soft Drinks', 'Water',
    'Juices', 'Mixers', 'Coffee & Tea', 'Meat', 'Poultry', 'Seafood', 'Vegetables', 'Fruit',
    'Herbs', 'Spices', 'Dairy & Eggs', 'Long Life', 'Dry Goods', 'Sauces & Condiments', 'Oils & Vinegars', 'Bakery',
    'Desserts', 'Frozen', 'Packaging', 'Cleaning',
)


# Units an invoice quantity can be expressed in ('unit' = per item/pack as sold)
INVOICE_QTY_UNITS = (
    ('unit', 'Unit'),
    ('kg', 'kg'),
    ('g', 'g'),
    ('L', 'L'),
    ('ml', 'ml'),
)
INVOICE_QTY_UNIT_VALUES = {value for value, _label in INVOICE_QTY_UNITS}

# Amount of the dimension's base unit (g or ml) in one of each unit
UNIT_DIMENSIONS = {
    'g': ('mass', Decimal('1')),
    'kg': ('mass', Decimal('1000')),
    'oz': ('mass', Decimal('28.3495')),
    'lb': ('mass', Decimal('453.592')),
    'ml': ('volume', Decimal('1')),
    'L': ('volume', Decimal('1000')),
    'tsp': ('volume', Decimal('5')),
    'tbsp': ('volume', Decimal('15')),
    'cup': ('volume', Decimal('250')),
}


# Spirits are stocked as 750 ml bottles so shots are measured in ml; a case is N bottles.
SPIRIT_CATEGORIES = ('Spirits', 'Liqueurs')
SPIRIT_BOTTLE_ML = Decimal('750')
SPIRIT_CASE_SIZES = (6, 12)
WINE_CATEGORIES = (
    'Wine', 'Sparkling Wine', 'White Wine', 'Red Wine', 'Rose Wine', 'Rosé Wine',
)
WINE_BOTTLE_ML = Decimal('750')
WINE_GLASS_ML = Decimal('125')
WINE_GLASS_UNIT = 'Gls'
_WINE_GLASS_RE = re.compile(
    r'(?:\(\s*(?:1\s*)?(?:glasses|glass|glss|gls)\s*\)|\b(?:1\s*)?(?:glasses|glass|glss|gls)\b)',
    re.IGNORECASE,
)

_CASE_PATTERNS = (
    re.compile(r'\b(\d{1,2})\s*[x×*]\s*\d+(\.\d+)?\s*(ml|cl|l|lt|ltr)\b', re.IGNORECASE),
    re.compile(r'\b(?:case|cs|ctn|carton|pack|pk)\s*(?:of\s*)?[x×]?\s*(\d{1,2})\b', re.IGNORECASE),
    re.compile(r'\b(\d{1,2})\s*(?:pk|pack|bot(?:tle)?s?|btl?s?)\b', re.IGNORECASE),
)


def is_spirit_category(category: str | None) -> bool:
    return (category or '').strip().lower() in {c.lower() for c in SPIRIT_CATEGORIES}


def is_spirit_sheet_group(group: str | None) -> bool:
    key = (group or '').strip().lower()
    return any(token in key for token in (
        'rum', 'vodka', 'gin', 'whisky', 'whiskey', 'brandy', 'cognac',
        'tequila', 'liqueur', 'aperitif',
    ))


def set_spirit_ml_count(item) -> Decimal | None:
    """Count spirits in ml. Returns the previous count factor if stored counts should be scaled."""
    if not is_spirit_category(item.category):
        return None
    unit = (item.unit or '').strip()
    pack = Decimal(item.pack_size or 1)
    if unit in ('', 'each', 'portion'):
        item.unit = 'ml'
        if pack == 1:
            item.pack_size = SPIRIT_BOTTLE_ML
    elif unit == 'L':
        item.unit = 'ml'
        item.pack_size = pack * Decimal('1000')
    old_unit = (item.count_unit or '').strip().lower()
    old_factor = Decimal(item.count_factor) if item.count_factor is not None else Decimal(item.pack_size or 1)
    if old_factor <= 0:
        old_factor = Decimal('1')
    already = old_unit == 'ml' and old_factor == 1 and (item.unit or '') == 'ml'
    item.count_unit = 'ml'
    item.count_factor = Decimal('1')
    if already:
        return None
    if old_unit in ('ml',):
        return None
    return old_factor


def is_wine_category(category: str | None) -> bool:
    return (category or '').strip().lower() in {c.lower() for c in WINE_CATEGORIES}


def is_wine_sheet_group(group: str | None) -> bool:
    key = (group or '').strip().lower()
    return any(token in key for token in (
        'sparkling wine', 'white wine', 'red wine', 'rose wine', 'rosé wine',
    ))


def is_wine_glass_name(name: str | None) -> bool:
    return bool(_WINE_GLASS_RE.search(name or ''))


def wine_count_label(name: str | None) -> str:
    return '125ml Gls' if is_wine_glass_name(name) else 'Bot'


def set_wine_count(item) -> bool:
    """Count wine as Bot, or 125 ml Gls when the name is a glass pour. Returns True if changed."""
    if not is_wine_category(item.category):
        return False
    if is_wine_glass_name(item.name):
        current = Decimal(item.count_factor) if item.count_factor is not None else None
        unit = (item.unit or '').strip()
        pack = Decimal(item.pack_size or 1)
        changed = False
        if unit in ('', 'each', 'portion') or (unit != 'ml' and pack == 1):
            item.unit = 'ml'
            item.pack_size = WINE_GLASS_ML
            changed = True
        elif unit != 'ml':
            item.unit = 'ml'
            changed = True
        if (item.count_unit or '') != WINE_GLASS_UNIT or current != WINE_GLASS_ML:
            item.count_unit = WINE_GLASS_UNIT
            item.count_factor = WINE_GLASS_ML
            changed = True
        return changed
    unit = (item.unit or '').strip()
    pack = Decimal(item.pack_size or 1)
    if unit == 'ml':
        factor = pack if pack >= 200 else WINE_BOTTLE_ML
    elif unit == 'L':
        factor = pack * Decimal('1000')
    else:
        factor = pack if pack > 0 else Decimal('1')
    current = Decimal(item.count_factor) if item.count_factor is not None else None
    if (item.count_unit or '') == 'Bot' and current == factor:
        return False
    item.count_unit = 'Bot'
    item.count_factor = factor
    return True


set_wine_bottle_count = set_wine_count


def case_bottles(description: str | None) -> int:
    """Bottles per invoice quantity read from text like '12x750ml', 'Case of 6', '6PK'; 1 if none."""
    text = description or ''
    for pattern in _CASE_PATTERNS:
        match = pattern.search(text)
        if match and int(match.group(1)) in SPIRIT_CASE_SIZES:
            return int(match.group(1))
    return 1


def unit_conversion(from_unit: str | None, to_unit: str | None) -> Decimal | None:
    """How many to_unit are in one from_unit, or None if not convertible (e.g. kg -> each)."""
    src = UNIT_DIMENSIONS.get(from_unit or '')
    dst = UNIT_DIMENSIONS.get(to_unit or '')
    if not src or not dst or src[0] != dst[0]:
        return None
    return src[1] / dst[1]


TWOPLACES = Decimal('0.01')


def to_decimal(value: Any, default: Decimal | None = None) -> Decimal | None:
    if value is None or value == '':
        return default

    try:
        return Decimal(str(value).strip().replace(',', ''))
    except (InvalidOperation, ValueError, TypeError, AttributeError):
        return default



def money(value: Decimal | float | int | None) -> Decimal:
    if value is None:
        return Decimal('0.00')
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def unit_cost(pack_cost: Decimal | None, pack_size: Decimal | None) -> Decimal:
    size = pack_size if pack_size is not None else Decimal('1')
    if size <= 0:
        size = Decimal('1')
    cost = pack_cost if pack_cost is not None else Decimal('0')
    return (cost / size).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)


def line_cost(quantity: Decimal | None, cost_per_unit: Decimal | None) -> Decimal:
    qty = quantity if quantity is not None else Decimal('0')
    per_unit = cost_per_unit if cost_per_unit is not None else Decimal('0')
    return money(qty * per_unit)


def recipe_total_cost(lines: list[dict]) -> Decimal:
    total = Decimal('0')
    for line in lines:
        if line.get('line_cost') is not None:
            total += money(line['line_cost'])
        else:
            total += line_cost(
                to_decimal(line.get('quantity'), Decimal('0')),
                to_decimal(line.get('cost_per_unit'), Decimal('0')),
            )
    return money(total)


# Sale price is treated as inclusive of VAT and service charge.
VAT_RATE = Decimal('0.15')
SERVICE_CHARGE_RATE = Decimal('0.10')
# Inclusive divisor: net × 1.15 × 1.10 = sale  ⇒  net = sale / 1.265
INCLUSIVE_TAX_DIVISOR = (Decimal('1') + VAT_RATE) * (Decimal('1') + SERVICE_CHARGE_RATE)


def net_sale_price(sale_price: Decimal | None) -> Decimal | None:
    """Strip 15% VAT and 10% service from an inclusive sale price."""
    sale = money(sale_price) if sale_price is not None else Decimal('0')
    if sale <= 0:
        return None
    return money(sale / INCLUSIVE_TAX_DIVISOR)


def gross_profit(sale_price: Decimal | None, cost: Decimal | None) -> Decimal | None:
    """Net sale (after VAT + service) − cost. None if no sale price."""
    net = net_sale_price(sale_price)
    if net is None:
        return None
    cost_amount = money(cost) if cost is not None else Decimal('0')
    return money(net - cost_amount)


def gross_margin_percent(sale_price: Decimal | None, cost: Decimal | None) -> Decimal | None:
    """Gross margin % on net sale after VAT + service. None if no sale price."""
    net = net_sale_price(sale_price)
    if net is None or net <= 0:
        return None
    cost_amount = money(cost) if cost is not None else Decimal('0')
    return money(((net - cost_amount) / net) * Decimal('100'))

