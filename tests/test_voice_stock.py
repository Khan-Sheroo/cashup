import unittest
from decimal import Decimal

from cashup import create_app, db
from cashup.models import (
    CostItem, CostItemAlias, CostItemConversion, Location, StockTake, StockTakeLine,
)
from cashup.stock.conversions import quantity_in_count_units
from cashup.stock.product_matching import match_product
from cashup.stock.services import add_stock_entry, delete_stock_entry, update_stock_entry
from cashup.stock.validation import StockEntryError
from cashup.stock.voice import parse_item_transcript, parse_transcript


class VoiceParserTests(unittest.TestCase):
    def _items(self, text):
        result = parse_transcript(text)
        self.assertFalse(result['requires_clarification'], result)
        return result['items']

    def test_castle_lite_bottles(self):
        item = self._items('Castle Lite, 48 bottles.')[0]
        self.assertEqual(item['product_name'], 'Castle Lite')
        self.assertEqual(item['quantity'], 48)
        self.assertEqual(item['unit'], 'bottle')

    def test_ive_got_savannas(self):
        item = self._items("I've got 12 Savannas.")[0]
        self.assertEqual(item['product_name'], 'Savannas')
        self.assertEqual(item['quantity'], 12)

    def test_jameson_two_bottles(self):
        item = self._items('Jameson, two bottles.')[0]
        self.assertEqual(item['product_name'], 'Jameson')
        self.assertEqual(item['quantity'], 2)
        self.assertEqual(item['unit'], 'bottle')

    def test_coke_200_mil(self):
        item = self._items('Coke 200 mil, 36 bottles.')[0]
        self.assertIn('Coke', item['product_name'])
        self.assertEqual(item['quantity'], 36)

    def test_cases_and_loose_bottles(self):
        items = self._items("I've got three cases of Castle Lite and six loose bottles.")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['unit'], 'case')
        self.assertEqual(items[0]['quantity'], 3)
        self.assertEqual(items[1]['quantity'], 6)
        self.assertEqual(items[1]['unit'], 'bottle')
        self.assertEqual(items[1]['product_name'], items[0]['product_name'])

    def test_two_and_a_half(self):
        item = self._items('Two and a half bottles of Jameson.')[0]
        self.assertEqual(item['quantity'], 2.5)
        self.assertEqual(item['unit'], 'bottle')
        self.assertEqual(item['product_name'], 'Jameson')

    def test_heineken_in_fridge(self):
        item = self._items('There are 24 Heineken bottles in the fridge.')[0]
        self.assertEqual(item['product_name'], 'Heineken')
        self.assertEqual(item['quantity'], 24)
        self.assertEqual(item['unit'], 'bottle')

    def test_multiple_products(self):
        items = self._items("Six bottles of Gordon's and 24 Savannas.")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['quantity'], 6)
        self.assertEqual(items[1]['quantity'], 24)

    def test_unclear_quantity(self):
        result = parse_transcript('About a dozen')
        self.assertTrue(result['requires_clarification'])

    def test_two_crates_no_product(self):
        result = parse_transcript('Two crates')
        self.assertTrue(result['requires_clarification'])

    def test_comma_separated_counts(self):
        items = self._items('seybrew 25, eku 9, Coca-Cola Zero, 37')
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]['product_name'].lower(), 'seybrew')
        self.assertEqual(items[0]['quantity'], 25)
        self.assertEqual(items[1]['product_name'].lower(), 'eku')
        self.assertEqual(items[1]['quantity'], 9)
        self.assertIn('coca', items[2]['product_name'].lower())
        self.assertEqual(items[2]['quantity'], 37)

    def test_mixer_list(self):
        items = self._items(
            'Ginger Ale 1, Tonic Water 2, Soda Water 8, Coke Zero 25, Bitter Lemon 20.'
        )
        self.assertEqual(len(items), 5)
        self.assertEqual(
            [(i['product_name'], i['quantity']) for i in items],
            [
                ('Ginger Ale', 1),
                ('Tonic Water', 2),
                ('Soda Water', 8),
                ('Coke Zero', 25),
                ('Bitter Lemon', 20),
            ],
        )

    def test_two_products_without_commas(self):
        items = self._items('coke 1 bitter lemon 2')
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['quantity'], 1)
        self.assertEqual(items[1]['quantity'], 2)
        self.assertIn('coke', items[0]['product_name'].lower())
        self.assertIn('bitter', items[1]['product_name'].lower())

    def test_coca_cola_and_tonic(self):
        catalogue = ['Coca-Cola', 'Tonic Water', 'Ginger Ale']
        items = parse_transcript('coca cola 1, tonic water 2', catalogue)['items']
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['quantity'], 1)
        self.assertEqual(items[1]['quantity'], 2)
        self.assertIn('cola', items[0]['product_name'].lower())
        self.assertIn('tonic', items[1]['product_name'].lower())

    def test_coca_cola_tonic_whisper_no_comma(self):
        catalogue = ['Coca-Cola', 'Tonic Water']
        items = parse_transcript('Coca-Cola 1 Tonic Water 2', catalogue)['items']
        self.assertEqual([(i['quantity']) for i in items], [1, 2])
        self.assertEqual(len(items), 2)

    def test_period_separated_counts(self):
        items = self._items('Coca-Cola 10. Soda Water 10.')
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['quantity'], 10)
        self.assertEqual(items[1]['quantity'], 10)
        self.assertIn('cola', items[0]['product_name'].lower())
        self.assertIn('soda', items[1]['product_name'].lower())

    def test_coca_cola_one_tonic_water_ten(self):
        result = parse_transcript('coca-cola one tonic water 10')
        items = result['items']
        self.assertFalse(result['requires_clarification'], result)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['quantity'], 1)
        self.assertEqual(items[1]['quantity'], 10)
        self.assertIn('cola', items[0]['product_name'].lower())
        self.assertIn('tonic', items[1]['product_name'].lower())
        self.assertNotIn('one', items[0]['product_name'].lower())

    def test_mixer_list_without_commas(self):
        items = self._items('Ginger Ale 1 Tonic Water 2 Soda Water 8 Coke Zero 25 Bitter Lemon 20')
        self.assertEqual(len(items), 5)
        self.assertEqual([i['quantity'] for i in items], [1, 2, 8, 25, 20])


class ItemVoiceParserTests(unittest.TestCase):
    def test_smirnoff_example(self):
        result = parse_item_transcript(
            'smirnoff vodka, measured in millilitre cost 10 , sale value 20'
        )
        self.assertEqual(result['name'].lower(), 'smirnoff vodka')
        self.assertEqual(result['unit'], 'ml')
        self.assertEqual(result['cost_price'], 10)
        self.assertEqual(result['sale_price'], 20)
        self.assertFalse(result['requires_clarification'], result)

    def test_category_rum(self):
        result = parse_item_transcript(
            'smirnoff vodka, category : rum, measured in millilitre cost 10 sale 20'
        )
        self.assertEqual(result['category'], 'Rum')
        self.assertEqual(result['name'].lower(), 'smirnoff vodka')
        self.assertEqual(result['sale_price'], 20)

    def test_sale_without_value_word(self):
        result = parse_item_transcript(
            'smirnoff vodka measured in millilitre cost 10 sale 20'
        )
        self.assertEqual(result['cost_price'], 10)
        self.assertEqual(result['sale_price'], 20)

    def test_item_without_sale(self):
        result = parse_item_transcript('Castle Lite, measured in each, cost 48')
        self.assertIn('castle', result['name'].lower())
        self.assertEqual(result['unit'], 'each')
        self.assertEqual(result['cost_price'], 48)
        self.assertIsNone(result['sale_price'])
        self.assertFalse(result['requires_clarification'], result)


class VoiceStockDbTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app('testing')
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.client = self.app.test_client()
        self.location = Location.query.filter_by(name='Bar').first() or Location(
            name='Bar', kind='outlet', sort_order=1,
        )
        if self.location.id is None:
            db.session.add(self.location)
            db.session.flush()
        self.lite = CostItem(
            name='Castle Lite 330ml', unit='ml', pack_size=330, cost_price=10,
            category='Beer', count_unit='Bot', count_factor=330, active=True,
        )
        self.coke200 = CostItem(
            name='Coca-Cola 200ml', unit='ml', pack_size=200, cost_price=5,
            category='Soft Drinks', count_unit='Bot', count_factor=200, active=True,
        )
        self.coke330 = CostItem(
            name='Coca-Cola 330ml', unit='ml', pack_size=330, cost_price=6,
            category='Soft Drinks', count_unit='Bot', count_factor=330, active=True,
        )
        self.jameson = CostItem(
            name='Jameson Irish Whiskey', unit='ml', pack_size=750, cost_price=20,
            category='Spirits', count_unit='Bot', count_factor=750, active=True,
        )
        db.session.add_all([self.lite, self.coke200, self.coke330, self.jameson])
        db.session.flush()
        db.session.add(CostItemAlias(
            item_id=self.lite.id, alias='Castle Light', alias_key='castle light',
        ))
        db.session.add(CostItemConversion(
            item_id=self.lite.id, source_unit='case', conversion_factor=24,
        ))
        self.take = StockTake(location_id=self.location.id, count_date=self.location.id and __import__('datetime').date.today())
        from datetime import date
        self.take.count_date = date.today()
        db.session.add(self.take)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        self.ctx.pop()

    def test_alias_match(self):
        match = match_product('Castle Light')
        self.assertEqual(match.match_status, 'matched')
        self.assertEqual(match.product_id, self.lite.id)

    def test_ambiguous_coke(self):
        match = match_product('Coke')
        self.assertEqual(match.match_status, 'ambiguous')
        ids = {c['id'] for c in match.candidates}
        self.assertIn(self.coke200.id, ids)
        self.assertIn(self.coke330.id, ids)

    def test_unmatched(self):
        match = match_product('XYZZY No Such Drink')
        self.assertEqual(match.match_status, 'unmatched')

    def test_case_conversion(self):
        counted = quantity_in_count_units(self.lite, Decimal(3), 'case')
        self.assertEqual(counted, Decimal(72))

    def test_missing_conversion(self):
        with self.assertRaises(StockEntryError) as ctx:
            quantity_in_count_units(self.jameson, Decimal(2), 'case')
        self.assertEqual(ctx.exception.code, 'missing_conversion')

    def test_same_count_unit(self):
        counted = quantity_in_count_units(self.lite, Decimal('2.5'), 'bottle')
        self.assertEqual(counted, Decimal('2.5'))

    def test_bottle_equals_unset_count_unit(self):
        wine = CostItem(
            name='Test Wine', unit='ml', pack_size=750, cost_price=1, active=True,
        )
        db.session.add(wine)
        db.session.flush()
        counted = quantity_in_count_units(wine, Decimal(2), 'bottle')
        self.assertEqual(counted, Decimal(2))

    def test_add_and_duplicate(self):
        first = add_stock_entry(self.take.id, self.lite.id, 10, 'bottle', 'manual')
        self.assertTrue(first['success'])
        dup = add_stock_entry(self.take.id, self.lite.id, 5, 'bottle', 'voice', 'five more')
        self.assertTrue(dup['duplicate'])
        added = add_stock_entry(
            self.take.id, self.lite.id, 5, 'bottle', 'voice', duplicate_action='add',
        )
        self.assertEqual(Decimal(str(added['entry']['quantity'])), Decimal(15))
        self.assertEqual(StockTakeLine.query.filter_by(stock_take_id=self.take.id).count(), 1)

    def test_negative_rejected(self):
        with self.assertRaises(StockEntryError):
            add_stock_entry(self.take.id, self.lite.id, -1, 'bottle')

    def test_invalid_product(self):
        with self.assertRaises(StockEntryError):
            add_stock_entry(self.take.id, 999999, 1, 'bottle')

    def test_edit_and_delete(self):
        saved = add_stock_entry(self.take.id, self.jameson.id, 2, 'bottle')
        entry_id = saved['entry']['id']
        updated = update_stock_entry(entry_id, quantity=3)
        self.assertEqual(updated['entry']['quantity'], 3)
        delete_stock_entry(entry_id)
        self.assertIsNone(StockTakeLine.query.get(entry_id))

    def test_completed_locked(self):
        add_stock_entry(self.take.id, self.lite.id, 1, 'bottle')
        self.take.status = 'confirmed'
        db.session.commit()
        with self.assertRaises(StockEntryError) as ctx:
            add_stock_entry(self.take.id, self.jameson.id, 1, 'bottle')
        self.assertEqual(ctx.exception.code, 'locked')

    def test_parse_api_without_cloud(self):
        res = self.client.post(
            f'/inventory/stocktakes/{self.take.id}/api/voice/parse',
            data={'transcript': 'Castle Light, 48 bottles'},
        )
        self.assertEqual(res.status_code, 200)
        payload = res.get_json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['items'][0]['matched_product_id'], self.lite.id)
        self.assertFalse(payload['requires_confirmation'])

    def test_entry_api_and_cashup_still_there(self):
        res = self.client.post(
            f'/inventory/stocktakes/{self.take.id}/api/entries',
            json={'product_id': self.lite.id, 'quantity': 4, 'unit': 'bottle'},
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()['success'])
        home = self.client.get('/cashup/new')
        self.assertIn(home.status_code, (200, 302, 308))

    def test_manual_without_ai_key(self):
        page = self.client.get(f'/inventory/stocktakes/{self.take.id}/voice')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'Manual entry', page.data)


if __name__ == '__main__':
    unittest.main()
