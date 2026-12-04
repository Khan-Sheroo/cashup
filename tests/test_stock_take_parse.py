from decimal import Decimal

from cashup.inventory_import import (
    _eval_count,
    _parse_headered_stock_rows,
    _parse_positional_stock_rows,
)


def test_positional_name_size_count():
    table = [
        ['SEYBREW', '', '330ML', '', '', '12'],
        ['TONIC 2LT', '', '2LT', '', '', '4'],
        ['', '', '500ML', '', '', '8'],
        ['COKE', '', '330ML', '', '', '20'],
    ]
    rows = _parse_positional_stock_rows(table)
    assert [(r['product_name'], r['size'], r['count']) for r in rows] == [
        ('SEYBREW', '330ML', Decimal('12')),
        ('TONIC 2LT', '2LT', Decimal('4')),
        ('TONIC 2LT', '500ML', Decimal('8')),
        ('COKE', '330ML', Decimal('20')),
    ]
    assert rows[2]['description'] == 'TONIC 2LT 500ML'


def test_positional_skips_headings_and_empty_counts():
    table = [
        ['BEERS', '', '', '', '', ''],
        ['HEINEKEN', '', '330ML', '', '', '6'],
        ['SOFT DRINKS', '', '', '', '', ''],
        ['SPRITE', '', '330ML', '', '', '3'],
        ['FANTA', '', '330ML', '', '', ''],
    ]
    rows = _parse_positional_stock_rows(table)
    assert [r['product_name'] for r in rows] == ['HEINEKEN', 'SPRITE']


def test_headered_description_and_physical_count():
    table = [
        ['Item ID', 'Description', 'Physical Count'],
        [12, 'Seybrew', 7],
        [None, 'Heading', None],
        ['', 'Coke Zero', '2.5'],
    ]
    rows = _parse_headered_stock_rows(table)
    assert len(rows) == 2
    assert rows[0]['item_id'] == 12
    assert rows[0]['description'] == 'Seybrew'
    assert rows[0]['count'] == Decimal('7')
    assert rows[1]['item_id'] is None
    assert rows[1]['count'] == Decimal('2.5')


def test_eval_count_sums_handwritten_closing():
    assert _eval_count('40 + 1400') == Decimal('1440')
    assert _eval_count('1000+800+1000') == Decimal('2800')
    assert _eval_count('0.36') is None
    assert _eval_count('') is None


def test_positional_uses_closing_not_opening_size():
    table = [
        ['Takamaka Koko', '1200', 'ml', '0.36', '', '40+1400'],
        ['Vodka', '', '', '', '', ''],
        ['Absolut Blue 750ml', '1450', 'ml', '0.40', '', '140+2000'],
    ]
    rows = _parse_positional_stock_rows(table)
    assert [(r['product_name'], r['size'], r['count']) for r in rows] == [
        ('Takamaka Koko', 'ml', Decimal('1440')),
        ('Absolut Blue 750ml', 'ml', Decimal('2140')),
    ]
