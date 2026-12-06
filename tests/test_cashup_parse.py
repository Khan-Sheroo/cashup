from decimal import Decimal
from datetime import date
import unittest

from cashup.cashup_import import assign_cashup_fields, match_staff, parse_date, parse_money
from cashup.routes import CARD_MACHINE_TERMINALS


class FakeStaff:
    def __init__(self, staff_id, name):
        self.id = staff_id
        self.name = name


STAFF = [
    FakeStaff(2, 'chill grill'),
    FakeStaff(4, 'Peace Bar'),
    FakeStaff(6, 'Beach Bed'),
    FakeStaff(5, 'Restaurant'),
]


NOTEBOOK = {
    'date': '02/12/2026',
    'outlets': [
        {
            'name': 'Chill Grill',
            'cash_scr': '1,540.00',
            'cash_eur': '70',
            'cash_total_scr': '2,520.00',
            'credit_card': '4,030.00',
            'turnover': '6,550.00',
        },
        {
            'name': 'Peace Bar',
            'cash_scr': 'N/A',
            'credit_card': '1,500.00',
            'turnover': '1,500.00',
        },
        {
            'name': 'Beach Beds',
            'cash_scr': '700.00',
            'credit_card': '700.00',
            'turnover': '1,400.00',
        },
        {
            'name': 'Restaurant',
            'cash_scr': '9,738.00',
            'cash_eur': '400',
            'cash_total_scr': '15,338.00',
            'credit_sale': '560.00',
            'credit_card': '34,735.00',
            'included_tips': '165',
            'turnover': '49,968.00',
        },
    ],
    'terminals': [
        {'id': '80002787', 'amounts': ['4030']},
        {'id': '80003886', 'amounts': ['1500']},
        {'id': '80002783', 'amounts': ['1150', '7405', '1620', '2830']},
        {'id': '80004223', 'amounts': ['285+6045']},
        {'id': '80004226', 'amounts': ['4215', '3005', '8380']},
        {'id': '2510500', 'amounts': ['100']},
    ],
}


class CashupParseTests(unittest.TestCase):
    def test_money_and_sums(self):
        self.assertEqual(parse_money('1,540.00'), Decimal('1540.00'))
        self.assertEqual(parse_money('N/A'), Decimal('0.00'))
        self.assertEqual(parse_money('1150+7405+1620+2830'), Decimal('13005.00'))
        self.assertEqual(parse_money('€70'), Decimal('70.00'))

    def test_date(self):
        self.assertEqual(parse_date('02/12/2026'), date(2026, 12, 2))
        self.assertEqual(
            parse_date('05/12/21', today=date(2026, 12, 6)),
            date(2026, 12, 5),
        )
        self.assertEqual(
            parse_date('2021-12-05', today=date(2026, 12, 6)),
            date(2026, 12, 5),
        )

    def test_staff_aliases(self):
        self.assertEqual(match_staff('CHILL GRILL', STAFF).id, 2)
        self.assertEqual(match_staff('Beach Beds', STAFF).name, 'Beach Bed')

    def test_assign_notebook_fields(self):
        mapped = assign_cashup_fields(NOTEBOOK, STAFF, CARD_MACHINE_TERMINALS)
        by_staff = {row['staff_name']: row for row in mapped['rows']}
        chill = by_staff['chill grill']
        self.assertEqual(chill['cash_scr'], Decimal('1540.00'))
        self.assertEqual(chill['cash_eur'], Decimal('70.00'))
        self.assertEqual(chill['credit_card'], Decimal('4030.00'))
        self.assertEqual(chill['turnover'], Decimal('6550.00'))
        self.assertEqual(by_staff['Peace Bar']['cash_scr'], Decimal('0.00'))
        self.assertEqual(by_staff['Beach Bed']['turnover'], Decimal('1400.00'))
        resto = by_staff['Restaurant']
        self.assertEqual(resto['credit_sale'], Decimal('560.00'))
        self.assertEqual(resto['cash_eur'], Decimal('400.00'))
        self.assertEqual(mapped['date'], date(2026, 12, 2))
        self.assertEqual(mapped['batches']['80002783'], Decimal('13005.00'))
        self.assertEqual(mapped['batches']['80004223'], Decimal('6330.00'))
        self.assertEqual(mapped['batches']['80004226'], Decimal('15600.00'))
        self.assertFalse(mapped['unmatched'])
        self.assertEqual(mapped['unknown_terminals'][0]['id'], '2510500')


if __name__ == '__main__':
    unittest.main()
