"""Daily report figures, following the Lazio Blu daily report workbook.

Food, beverage, miscellaneous and the lunch and breakfast totals are entered.
Average spend is the total divided by covers or pax.
The tips-owed levy is the 4% column on that sheet.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MONEY = Decimal('0.01')
LEVY_RATE = Decimal('0.04')

WEATHER_OPTIONS = (
    'Average day',
    'Rainy Day',
    'Beautiful day',
    'Miserable day',
    'Harsh winds',
)
WIND_OPTIONS = (
    'Light Breeze',
    'Blowing gales',
    'No wind',
    'Fresh wind',
)
TEMPERATURE_OPTIONS = (
    'Chillie',
    'Hot',
    'Freezing',
    'Warm',
)
MANAGEMENT_PROMOS = (
    'Promo food - Management Tasting Plate',
    'Bread',
    'Tasters',
)
# One input per person. Waiters and bar sit on their own cells.
STAFF_SLOTS = (
    ('management', 3),
    ('lunch_managers', 3),
    ('breakfast_managers', 3),
    ('kitchen_pass', 2),
    ('bar', 4),
    ('bar_backs', 4),
    ('waiters', 8),
    ('runners', 4),
    ('hostess', 2),
)

_SERVICE_FIELDS = ('covers', 'food', 'bev', 'misc', 'total', 'pax')


def money(value) -> Decimal:
    text = str(value if value is not None else '').strip().replace(',', '')
    if not text:
        return Decimal('0.00')
    try:
        amount = Decimal(text)
    except (InvalidOperation, ValueError):
        return Decimal('0.00')
    return amount.quantize(MONEY, rounding=ROUND_HALF_UP)


def _div(numerator, denominator) -> Decimal | None:
    if denominator == 0:
        return None
    return (numerator / denominator).quantize(MONEY, rounding=ROUND_HALF_UP)


def _blank_service():
    return {field: '' for field in _SERVICE_FIELDS}


def _staff_names(value, count):
    """Fixed name cells. A comma-separated string fills the cells in order."""
    if isinstance(value, list):
        names = [str(item or '').strip() for item in value]
    else:
        text = str(value or '').strip()
        names = [part.strip() for part in text.split(',')] if text else []
    if len(names) < count:
        names.extend([''] * (count - len(names)))
    return names[:count]


def _lines(rows, fields, keep_named=False):
    cleaned = []
    for raw in rows or []:
        if not isinstance(raw, dict):
            continue
        row = {field: str(raw.get(field) or '').strip() for field in fields}
        if keep_named:
            if row.get('item') or any(row.get(field) for field in fields if field != 'item'):
                cleaned.append(row)
        elif any(row.values()):
            cleaned.append(row)
    return cleaned


def empty_payload() -> dict:
    return {
        'compiled_by': '',
        'entire': _blank_service(),
        'lunch': _blank_service(),
        'breakfast': _blank_service(),
        'functions': [
            {'deposit': '', 'guests': '', 'bill': '', 'table': '', 'contact': ''}
            for _ in range(4)
        ],
        'staff': {key: [''] * count for key, count in STAFF_SLOTS},
        'info': {
            'reservations_lunch': '',
            'reservations_breakfast': '',
            'walkins_lunch': '',
            'walkins_breakfast': '',
            'noshows_lunch': '',
            'noshows_breakfast': '',
            'weather': '',
            'wind': '',
            'temperature': '',
            'specials': '',
            'regulars': '',
            'comments': '',
        },
        'notes': {
            'breakfast': '',
            'lunch': '',
            'staff': '',
            'bag_search': '',
            'maintenance': '',
            'garden': '',
            'lost_found': '',
            'cashup': '',
        },
        'stock': [],
        'voids_bev': [],
        'voids_food': [],
        'discounts_bev': [],
        'discounts_food': [],
        'promos_bev': [],
        'promos_food': [],
        'promos_mgmt': [{'item': name, 'amount': ''} for name in MANAGEMENT_PROMOS],
        'tips': [],
        'waiters': [],
        'cc_batches': '',
        'total_cash': '',
        'votes': {'runners': [], 'barmen': [], 'barbacks': []},
    }


def normalize_payload(raw) -> dict:
    """Fill missing sections so a saved report can always be rendered."""
    base = empty_payload()
    if not isinstance(raw, dict):
        return base
    base['compiled_by'] = str(raw.get('compiled_by') or '').strip()
    for key in ('entire', 'lunch', 'breakfast'):
        source = raw.get(key) if isinstance(raw.get(key), dict) else {}
        for field in _SERVICE_FIELDS:
            base[key][field] = str(source.get(field) or '').strip()
    functions = []
    for index in range(4):
        source = {}
        if isinstance(raw.get('functions'), list) and index < len(raw['functions']):
            if isinstance(raw['functions'][index], dict):
                source = raw['functions'][index]
        functions.append({
            'deposit': str(source.get('deposit') or '').strip(),
            'guests': str(source.get('guests') or '').strip(),
            'bill': str(source.get('bill') or '').strip(),
            'table': str(source.get('table') or '').strip(),
            'contact': str(source.get('contact') or '').strip(),
        })
    base['functions'] = functions
    staff = raw.get('staff') if isinstance(raw.get('staff'), dict) else {}
    for key, count in STAFF_SLOTS:
        base['staff'][key] = _staff_names(staff.get(key), count)
    info = raw.get('info') if isinstance(raw.get('info'), dict) else {}
    for key in base['info']:
        base['info'][key] = str(info.get(key) or '').strip()
    notes = raw.get('notes') if isinstance(raw.get('notes'), dict) else {}
    for key in base['notes']:
        base['notes'][key] = str(notes.get(key) or '').strip()
    base['stock'] = _lines(raw.get('stock'), ('item', 'units_out', 'units_in', 'reason'))
    base['voids_bev'] = _lines(raw.get('voids_bev'), ('item', 'value', 'employee', 'manager', 'reason'))
    base['voids_food'] = _lines(raw.get('voids_food'), ('item', 'value', 'employee', 'manager', 'reason'))
    base['discounts_bev'] = _lines(raw.get('discounts_bev'), ('item', 'amount', 'employee', 'reason'))
    base['discounts_food'] = _lines(raw.get('discounts_food'), ('item', 'amount', 'employee', 'reason'))
    base['promos_bev'] = _lines(raw.get('promos_bev'), ('item', 'amount', 'employee', 'reason'))
    base['promos_food'] = _lines(raw.get('promos_food'), ('item', 'amount', 'employee', 'reason'))
    promos = _lines(raw.get('promos_mgmt'), ('item', 'amount'), keep_named=True)
    if not promos:
        promos = [{'item': name, 'amount': ''} for name in MANAGEMENT_PROMOS]
    base['promos_mgmt'] = promos
    base['tips'] = _lines(raw.get('tips'), ('employee', 'gross', 'reason'))
    base['waiters'] = _lines(
        raw.get('waiters'),
        ('name', 'total', 'tips', 'non_banking', 'eft', 'cards', 'payouts', 'comments'),
    )
    base['cc_batches'] = str(raw.get('cc_batches') or '').strip()
    base['total_cash'] = str(raw.get('total_cash') or '').strip()
    votes = raw.get('votes') if isinstance(raw.get('votes'), dict) else {}
    for group in ('runners', 'barmen', 'barbacks'):
        base['votes'][group] = _lines(votes.get(group), ('name', 'breakages', 'hours', 'tip'))
    return base


def _sum_field(rows, field) -> Decimal:
    return sum((money(row.get(field)) for row in rows), Decimal('0.00')).quantize(MONEY)


def calculate_report(payload: dict) -> dict:
    """Derived figures for one normalised daily report."""
    entire = payload['entire']
    lunch = payload['lunch']
    breakfast = payload['breakfast']
    entire_total = money(entire['total'])
    entire_covers = money(entire['covers'])
    lunch_pax = money(lunch['pax'])
    lunch_total = money(lunch['total'])
    breakfast_total = money(breakfast['total'])
    breakfast_pax = money(breakfast['pax'])
    breakfast_food = money(breakfast['food'])
    breakfast_bev = money(breakfast['bev'])
    breakfast_misc = money(breakfast['misc'])

    deposits = Decimal('0.00')
    guests = Decimal('0.00')
    bills = Decimal('0.00')
    for func in payload['functions']:
        deposits += money(func['deposit'])
        guests += money(func['guests'])
        bills += money(func['bill'])
    deposits = deposits.quantize(MONEY)
    guests = guests.quantize(MONEY)
    bills = bills.quantize(MONEY)

    tips = []
    tips_gross = Decimal('0.00')
    tips_levy = Decimal('0.00')
    for row in payload['tips']:
        gross = money(row['gross'])
        levy = (gross * LEVY_RATE).quantize(MONEY, rounding=ROUND_HALF_UP)
        net = (gross - levy).quantize(MONEY)
        tips.append({**row, 'gross_amount': gross, 'levy': levy, 'net': net})
        tips_gross += gross
        tips_levy += levy
    tips_gross = tips_gross.quantize(MONEY)
    tips_levy = tips_levy.quantize(MONEY)

    waiters = []
    totals = {key: Decimal('0.00') for key in (
        'total', 'tips', 'non_banking', 'eft', 'cards', 'payouts', 'nett', 'due',
    )}
    for row in payload['waiters']:
        total = money(row['total'])
        tips_less = money(row['tips'])
        non_banking = money(row['non_banking'])
        eft = money(row['eft'])
        cards = money(row['cards'])
        payouts = money(row['payouts'])
        nett = (total - non_banking - tips_less).quantize(MONEY)
        due = (nett - cards + tips_less - eft - non_banking).quantize(MONEY)
        waiters.append({**row, 'nett': nett, 'due': due})
        totals['total'] += total
        totals['tips'] += tips_less
        totals['non_banking'] += non_banking
        totals['eft'] += eft
        totals['cards'] += cards
        totals['payouts'] += payouts
        totals['nett'] += nett
        totals['due'] += due
    for key in totals:
        totals[key] = totals[key].quantize(MONEY)

    votes = {}
    for group in ('runners', 'barmen', 'barbacks'):
        people = []
        for row in payload['votes'][group]:
            tip = money(row['tip'])
            breakages = money(row['breakages'])
            people.append({
                **row,
                'owed': (tip - breakages).quantize(MONEY),
            })
        votes[group] = people

    voids_bev = _sum_field(payload['voids_bev'], 'value')
    voids_food = _sum_field(payload['voids_food'], 'value')
    disc_bev = _sum_field(payload['discounts_bev'], 'amount')
    disc_food = _sum_field(payload['discounts_food'], 'amount')
    promo_bev = _sum_field(payload['promos_bev'], 'amount')
    promo_food = _sum_field(payload['promos_food'], 'amount')
    promo_mgmt = _sum_field(payload['promos_mgmt'], 'amount')

    return {
        'breakfast_food': breakfast_food,
        'breakfast_bev': breakfast_bev,
        'breakfast_misc': breakfast_misc,
        'lunch_total': lunch_total,
        'entire_ave': _div(entire_total, entire_covers),
        'lunch_ave': _div(lunch_total, lunch_pax),
        'breakfast_ave': _div(breakfast_total, breakfast_pax),
        'func_deposit': deposits,
        'func_pax': guests,
        'func_bill': bills,
        'func_pct': _div(bills * Decimal('100'), entire_total),
        'func_aph': _div(bills, guests),
        'voids_bev': voids_bev,
        'voids_food': voids_food,
        'voids_all': (voids_bev + voids_food).quantize(MONEY),
        'disc_bev': disc_bev,
        'disc_food': disc_food,
        'disc_all': (disc_bev + disc_food).quantize(MONEY),
        'promo_bev': promo_bev,
        'promo_food': promo_food,
        'promo_mgmt': promo_mgmt,
        'promo_all': (promo_bev + promo_food + promo_mgmt).quantize(MONEY),
        'tips': tips,
        'tips_gross': tips_gross,
        'tips_levy': tips_levy,
        'tips_net': (tips_gross - tips_levy).quantize(MONEY),
        'waiters': waiters,
        'waiter_totals': totals,
        'votes': votes,
    }


def _column(form, name) -> list[str]:
    return [str(value or '').strip() for value in form.getlist(name)]


def _zip_lines(form, prefix, fields, keep_named=False) -> list[dict]:
    columns = {field: _column(form, f'{prefix}_{field}') for field in fields}
    count = max((len(values) for values in columns.values()), default=0)
    rows = []
    for index in range(count):
        row = {
            field: (columns[field][index] if index < len(columns[field]) else '')
            for field in fields
        }
        if keep_named:
            if row.get('item') or any(row[field] for field in fields if field != 'item'):
                rows.append(row)
        elif any(row.values()):
            rows.append(row)
    return rows


def payload_from_form(form) -> dict:
    """Read the daily report form into the stored shape."""
    payload = empty_payload()
    payload['compiled_by'] = str(form.get('compiled_by') or '').strip()
    for key, fields in (
        ('entire', ('covers', 'food', 'bev', 'misc', 'total')),
        ('lunch', ('pax', 'food', 'bev', 'misc', 'total')),
        ('breakfast', ('pax', 'food', 'bev', 'misc', 'total')),
    ):
        for field in fields:
            payload[key][field] = str(form.get(f'{key}_{field}') or '').strip()
    functions = []
    for index in range(4):
        functions.append({
            'deposit': str(form.get(f'func_deposit_{index}') or '').strip(),
            'guests': str(form.get(f'func_guests_{index}') or '').strip(),
            'bill': str(form.get(f'func_bill_{index}') or '').strip(),
            'table': str(form.get(f'func_table_{index}') or '').strip(),
            'contact': str(form.get(f'func_contact_{index}') or '').strip(),
        })
    payload['functions'] = functions
    for key, count in STAFF_SLOTS:
        payload['staff'][key] = _staff_names(form.getlist(f'staff_{key}'), count)
    for key in payload['info']:
        payload['info'][key] = str(form.get(f'info_{key}') or '').strip()
    for key in payload['notes']:
        payload['notes'][key] = str(form.get(f'note_{key}') or '').strip()
    payload['stock'] = _zip_lines(form, 'stock', ('item', 'units_out', 'units_in', 'reason'))
    payload['voids_bev'] = _zip_lines(form, 'void_bev', ('item', 'value', 'employee', 'manager', 'reason'))
    payload['voids_food'] = _zip_lines(form, 'void_food', ('item', 'value', 'employee', 'manager', 'reason'))
    payload['discounts_bev'] = _zip_lines(form, 'disc_bev', ('item', 'amount', 'employee', 'reason'))
    payload['discounts_food'] = _zip_lines(form, 'disc_food', ('item', 'amount', 'employee', 'reason'))
    payload['promos_bev'] = _zip_lines(form, 'promo_bev', ('item', 'amount', 'employee', 'reason'))
    payload['promos_food'] = _zip_lines(form, 'promo_food', ('item', 'amount', 'employee', 'reason'))
    payload['promos_mgmt'] = _zip_lines(form, 'promo_mgmt', ('item', 'amount'), keep_named=True)
    if not payload['promos_mgmt']:
        payload['promos_mgmt'] = [{'item': name, 'amount': ''} for name in MANAGEMENT_PROMOS]
    payload['tips'] = _zip_lines(form, 'tip', ('employee', 'gross', 'reason'))
    payload['waiters'] = _zip_lines(
        form, 'waiter',
        ('name', 'total', 'tips', 'non_banking', 'eft', 'cards', 'payouts', 'comments'),
    )
    payload['cc_batches'] = str(form.get('cc_batches') or '').strip()
    payload['total_cash'] = str(form.get('total_cash') or '').strip()
    for group in ('runners', 'barmen', 'barbacks'):
        payload['votes'][group] = _zip_lines(
            form, f'vote_{group}', ('name', 'breakages', 'hours', 'tip'),
        )
    return normalize_payload(payload)
