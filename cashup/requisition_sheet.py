"""Weekly Store Room requisition sheet: outlets, day columns, and store catalogue names."""
from __future__ import annotations

from datetime import date, timedelta

from cashup.inventory_import import normalize_name, suggest_match
from cashup.models import CostItem, CostItemAlias, Location
from cashup.recipe_util import is_spirit_sheet_group, is_wine_sheet_group, wine_count_label

WEEK_DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
WEEK_LABELS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')

# Printed store sheet names, grouped as on the Mabuya store list.
SHEET_GROUPS: list[tuple[str, tuple[str, ...]]] = [
    ('Champagne and Sparkling Wine', (
        'Lamberti Prosecco', 'Astoria Prosecco', 'Veuve Clicquot Yellow Lable',
        'Moed & Chandon Brut Imperial', 'Couche Rose Desir', 'Moet & Chandon Rose',
        'N.V MOET & CHARDON ICE IMPERIAL', 'N.V VEUVE CLIQUOR YELLOW LABEL 375 ML',
        'Vino Frizzante Prosecco', 'Bolla Organic Prosecco',
    )),
    ('White Wine', (
        'La Chablisienne Chablis', 'Porcupine Ridge Sauvignon Blanck', 'Nordest Doc',
        'Boschendal Blanc de Noir', 'Kleine Zalze Sauvignon Blanc', 'La Hunaudiere Saumu',
        '2020 COLLIO PINOT GRIGIO ITALY', 'Studio Blanc', '2019 BOUCHARD FINLAYSON SOUTH AFRICA',
        'Torre Del Vascovi Chardonnay', 'TORRE DEL VASCOVI C.PINOT GRIGIO (GLASS)',
        '2021 FALSE BAY SOUTH AFRICA',
    )),
    ('Red Wine', (
        'La Vierge Michael Adams', 'Domaine Weinbach Pinot Noir', 'Chateau Terssier',
        'Chateauneuf Du Pape', 'Cotes Du Rhone Grenache',
        'TORRE DEL VASCOVI C. SAUVIGNON BOTTLE', 'Torre Del Vascovi Merlot gls',
    )),
    ('Rose Wine', (
        'LA VIE EN ROSE BIO ROSE 2024 750ML',
        'FALSE BAY "WHOLE BUNCH"MOUVERDE/CINSAULT ROSE 750ML',
        'CHATEAU MINUTY Cote de Provence Cru Classe "PRESTIGE ROSE"', 'Whispering Angel',
        'Delle Venezie Pinot Grigio Rose', 'BARDOLINO CHIARETTO GLASS',
        '2021 COTE DE PROVENCE MIRAVAL FRANCE', 'Porcupine Ridge Rose',
    )),
    ('Rum', (
        'Takamaka Blanc', 'Takamaka Dark', 'Takamaka Zannannan', 'Takamaka Coco Rum',
        'Takamaka Extra Noir', 'Takamaka Zepis Kreol', 'Takamaka Rum Zenn',
        'Takamaka Overroof', 'Vasco Infused Coffee Rum',
    )),
    ('Vodka', ('Absolut Vodka', "L'OR Vodka")),
    ('Gin', (
        'SEYGIN', 'GIN BOMBAY SAPPHIRE', 'HENDRICKS', 'Beefeater Pink London Dry',
        'Beefeater London Dry Gin', 'Tanquery Gin', 'GORDONS LONDON DRY',
    )),
    ('Whisky', (
        'JACK DANIELS', 'Johnnie Walker Red', 'CHIVAS', 'Monkey Shoulder', 'Jamesons',
    )),
    ('Brandy & Cognac', ('St. Remy VSOP', 'Hennessy VSOP', 'Hennessy VS')),
    ('Tequila', ('Olmeca Blanco', 'Olmeca Tequila Silver')),
    ('Liqueur', ('Amarula', 'Triple Sec', 'Blue Curasao', 'Lychee Liqueur')),
    ('Aperitif and Bitter', (
        'Aperol', 'Angostura bitter', 'Martini Rose', 'Ricard', 'Campari',
    )),
    ('Beer', (
        'Eku', 'Seybrew', 'GUINESS', 'Savana Cider', 'Slow Turtle Cider 280ml',
        'SeyBrew Keg Beer', 'Beer Keg 20L',
    )),
    ('Soft Drink', (
        'Ginger Ale 280ml', 'TONIC', 'Soda', 'COCA COLA ZERO', 'BITTER LEMON',
        'Coca Cola', 'Sprite', 'FANTA',
    )),
    ('Water', (
        'San Pellegrino', 'San Pellegrino 1L', 'Still Water 1L', 'Eira 700ml',
        'Almond Syrup',
    )),
]


def week_monday(value: date) -> date:
    return value - timedelta(days=value.weekday())


def week_dates(monday: date) -> list[date]:
    return [monday + timedelta(days=i) for i in range(7)]


def outlet_label(location: Location) -> str:
    if location.name.lower() == 'bar':
        return 'Main Bar'
    return location.name


def requisition_outlets() -> list[Location]:
    wanted = {'bar', 'chill grill', 'peace bar'}
    return [
        loc for loc in Location.ordered()
        if loc.kind != 'store' and loc.name.lower() in wanted
    ]


def _match_candidates() -> dict[str, int]:
    candidates = {
        normalize_name(item.name): item.id
        for item in CostItem.query.filter_by(active=True).all()
    }
    for alias in CostItemAlias.query.all():
        candidates.setdefault(alias.alias_key, alias.item_id)
    return candidates


def resolve_sheet_items() -> list[dict]:
    """Catalogue rows for the printed weekly sheet, using stock-take aliases where they exist."""
    candidates = _match_candidates()
    items_by_id = {item.id: item for item in CostItem.query.all()}
    rows = []
    seen = set()
    for group, names in SHEET_GROUPS:
        for name in names:
            unused = {key: value for key, value in candidates.items() if value not in seen}
            item_id = suggest_match(name, unused, cutoff=0.84) or suggest_match(name, candidates, cutoff=0.94)
            if item_id in seen:
                item_id = None
            item = items_by_id.get(item_id) if item_id else None
            if item is not None:
                seen.add(item.id)
            display_name = item.name if item is not None else name
            unit = item.count_unit_label() if item is not None else ''
            if is_wine_sheet_group(group):
                unit = wine_count_label(f'{name} {display_name}')
            elif is_spirit_sheet_group(group):
                unit = 'ml'
            rows.append({
                'group': group,
                'sheet_name': name,
                'item': item,
                'name': display_name,
                'unit': unit,
            })
    return rows
