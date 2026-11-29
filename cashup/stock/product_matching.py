"""Match spoken product names to CostItem rows and aliases."""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field

from cashup.inventory_import import normalize_name
from cashup.models import CostItem, CostItemAlias

AMBIGUOUS_CUTOFF = 0.72
AUTO_MATCH_CUTOFF = 0.92
CANDIDATE_LIMIT = 8

NAME_NICKNAMES = {
    'coke': 'coca cola',
    'coca': 'coca cola',
    'coke cola': 'coca cola',
    'savannas': 'savanna',
    'heinekens': 'heineken',
}


def _spoken_keys(name: str) -> set[str]:
    key = normalize_name(name)
    keys = {key} if key else set()
    if key.endswith('s') and len(key) > 3:
        keys.add(key[:-1])
    expanded = set(keys)
    for spoken in keys:
        if spoken in NAME_NICKNAMES:
            expanded.add(NAME_NICKNAMES[spoken])
    return {item for item in expanded if item}


@dataclass
class ProductMatch:
    product_id: int | None = None
    product_name: str | None = None
    match_method: str | None = None
    match_status: str = 'unmatched'
    confidence: float = 0.0
    candidates: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = {
            'matched_product_id': self.product_id,
            'matched_product_name': self.product_name,
            'match_method': self.match_method,
            'match_status': self.match_status,
            'confidence': round(self.confidence, 3),
        }
        if self.candidates:
            data['candidates'] = self.candidates
        return data


def _candidate(item: CostItem) -> dict:
    return {
        'id': item.id,
        'name': item.name,
        'count_unit': item.count_unit_label(),
        'category': item.category or '',
    }


def _all_active_items() -> list[CostItem]:
    return CostItem.query.filter_by(active=True).all()


def match_product(spoken_name: str | None) -> ProductMatch:
    name = (spoken_name or '').strip()
    if not name:
        return ProductMatch(match_status='unmatched', match_method=None)

    items = _all_active_items()
    if not items:
        return ProductMatch(match_status='unmatched')

    exact = {item.name.lower(): item for item in items}
    if name.lower() in exact:
        item = exact[name.lower()]
        return ProductMatch(
            product_id=item.id,
            product_name=item.name,
            match_method='exact_name',
            match_status='matched',
            confidence=1.0,
        )

    spoken_keys = _spoken_keys(name)
    alias_key = normalize_name(name)
    aliases = CostItemAlias.query.all()
    alias_hits = [
        alias for alias in aliases
        if alias.alias_key in spoken_keys or alias.alias.lower() == name.lower()
    ]
    alias_items = []
    seen = set()
    for alias in alias_hits:
        item = alias.item
        if item is None or not item.active or item.id in seen:
            continue
        seen.add(item.id)
        alias_items.append(item)
    if len(alias_items) == 1:
        item = alias_items[0]
        return ProductMatch(
            product_id=item.id,
            product_name=item.name,
            match_method='exact_alias',
            match_status='matched',
            confidence=1.0,
        )
    if len(alias_items) > 1:
        return ProductMatch(
            match_status='ambiguous',
            match_method='exact_alias',
            confidence=0.5,
            candidates=[_candidate(item) for item in alias_items],
        )

    normalised = {normalize_name(item.name): item for item in items}
    exact_norm = [item for key, item in normalised.items() if key in spoken_keys]
    if len(exact_norm) == 1:
        item = exact_norm[0]
        return ProductMatch(
            product_id=item.id,
            product_name=item.name,
            match_method='normalised_name',
            match_status='matched',
            confidence=0.97,
        )
    if len(exact_norm) > 1:
        return ProductMatch(
            match_status='ambiguous',
            match_method='normalised_name',
            confidence=0.5,
            candidates=[_candidate(item) for item in exact_norm],
        )

    scored: list[tuple[float, CostItem]] = []
    for item in items:
        item_key = normalize_name(item.name)
        ratio = 0.0
        for spoken in spoken_keys:
            ratio = max(ratio, difflib.SequenceMatcher(None, spoken, item_key).ratio())
            if spoken and spoken in item_key:
                ratio = max(ratio, 0.88)
            if item_key and item_key in spoken:
                ratio = max(ratio, 0.84)
        for alias in item.voice_aliases:
            for spoken in spoken_keys:
                alias_ratio = difflib.SequenceMatcher(None, spoken, alias.alias_key).ratio()
                if spoken and spoken in alias.alias_key:
                    alias_ratio = max(alias_ratio, 0.88)
                ratio = max(ratio, alias_ratio)
        if ratio >= AMBIGUOUS_CUTOFF:
            scored.append((ratio, item))
    scored.sort(key=lambda row: row[0], reverse=True)

    if not scored:
        return ProductMatch(match_status='unmatched', match_method='fuzzy')

    best_score, best_item = scored[0]
    close = [
        item for score, item in scored
        if score >= AMBIGUOUS_CUTOFF and (score >= best_score - 0.04 or item.id == best_item.id)
    ]
    # Same family names (Coke 200ml vs Coke 330ml) must not auto-pick.
    family = [
        item for score, item in scored
        if score >= AMBIGUOUS_CUTOFF and any(
            spoken in normalize_name(item.name) or normalize_name(item.name).startswith(spoken)
            for spoken in spoken_keys if spoken
        )
    ]
    if len(family) > 1:
        return ProductMatch(
            match_status='ambiguous',
            match_method='fuzzy',
            confidence=best_score,
            candidates=[_candidate(item) for item in family[:CANDIDATE_LIMIT]],
        )
    if len(close) > 1 and best_score < 0.98:
        return ProductMatch(
            match_status='ambiguous',
            match_method='fuzzy',
            confidence=best_score,
            candidates=[_candidate(item) for item in close[:CANDIDATE_LIMIT]],
        )
    if best_score >= AUTO_MATCH_CUTOFF:
        return ProductMatch(
            product_id=best_item.id,
            product_name=best_item.name,
            match_method='fuzzy',
            match_status='matched',
            confidence=best_score,
        )
    return ProductMatch(
        match_status='ambiguous',
        match_method='fuzzy',
        confidence=best_score,
        candidates=[_candidate(best_item)],
    )


def catalogue_names() -> list[str]:
    names = [item.name for item in _all_active_items()]
    aliases = [alias.alias for alias in CostItemAlias.query.all()]
    return names + aliases
