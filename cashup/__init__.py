import json
import os
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text

db = SQLAlchemy()

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / '.env', encoding='utf-8-sig', override=True)


def _ensure_schema(app):
    """Add columns/tables that create_all won't alter on existing SQLite DBs."""
    with app.app_context():
        db.create_all()
        inspector = inspect(db.engine)
        tables = inspector.get_table_names()

        if 'cashup' in tables:
            columns = {c['name'] for c in inspector.get_columns('cashup')}
            if 'tip_outs_json' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text('ALTER TABLE cashup ADD COLUMN tip_outs_json TEXT'))
            if 'credit_sale' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE cashup ADD COLUMN credit_sale NUMERIC(10, 2) '
                        'DEFAULT 0 NOT NULL'
                    ))
            if 'cash_scr' not in columns:
                with db.engine.begin() as conn:
                    for name in ('cash_scr', 'cash_usd', 'cash_eur'):
                        conn.execute(text(
                            f'ALTER TABLE cashup ADD COLUMN {name} NUMERIC(10, 2) '
                            'DEFAULT 0 NOT NULL'
                        ))
                    conn.execute(text(
                        'UPDATE cashup SET cash_scr = cash_total '
                        'WHERE COALESCE(cash_scr, 0) = 0 '
                        'AND COALESCE(cash_usd, 0) = 0 '
                        'AND COALESCE(cash_eur, 0) = 0 '
                        'AND COALESCE(cash_total, 0) != 0'
                    ))
                _disable_tip_columns()

        if 'daily_summary' in tables:
            columns = {c['name'] for c in inspector.get_columns('daily_summary')}
            if 'manager_note' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text('ALTER TABLE daily_summary ADD COLUMN manager_note TEXT'))

        if 'waiter_tip' in tables:
            columns = {c['name'] for c in inspector.get_columns('waiter_tip')}
            if 'manual' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE waiter_tip ADD COLUMN manual BOOLEAN DEFAULT 0 NOT NULL'
                    ))

        if 'staff_document' in tables:
            columns = {c['name'] for c in inspector.get_columns('staff_document')}
            if 'folder_id' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE staff_document ADD COLUMN folder_id INTEGER '
                        'REFERENCES staff_folder(id)'
                    ))

        if 'cost_item' in tables:
            columns = {c['name'] for c in inspector.get_columns('cost_item')}
            if 'pack_size' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE cost_item ADD COLUMN pack_size NUMERIC(12, 4) '
                        'DEFAULT 1 NOT NULL'
                    ))
            new_item_columns = {
                'category': 'VARCHAR(80)',
                'count_unit': 'VARCHAR(20)',
                'count_factor': 'NUMERIC(12, 4)',
                'par_level': 'NUMERIC(12, 4)',
                'sale_price': 'NUMERIC(12, 4)',
            }
            for name, col_type in new_item_columns.items():
                if name not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text(f'ALTER TABLE cost_item ADD COLUMN {name} {col_type}'))

        if 'recipe' in tables:
            columns = {c['name'] for c in inspector.get_columns('recipe')}
            if 'location_id' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE recipe ADD COLUMN location_id INTEGER '
                        'REFERENCES location(id)'
                    ))
            batch_columns = {
                'is_batch': 'BOOLEAN DEFAULT 0 NOT NULL',
                'yield_qty': 'NUMERIC(12, 4)',
                'yield_unit': 'VARCHAR(20)',
                'portion_qty': 'NUMERIC(12, 4)',
                'output_item_id': 'INTEGER REFERENCES cost_item(id)',
            }
            for name, col_type in batch_columns.items():
                if name not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text(f'ALTER TABLE recipe ADD COLUMN {name} {col_type}'))

        if 'stock_movement' in tables:
            columns = {c['name'] for c in inspector.get_columns('stock_movement')}
            if 'production_run_id' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE stock_movement ADD COLUMN production_run_id INTEGER '
                        'REFERENCES production_run(id)'
                    ))

        for table in ('invoice_line', 'supplier_item_alias'):
            if table in tables:
                columns = {c['name'] for c in inspector.get_columns(table)}
                if 'qty_unit' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text(
                            f"ALTER TABLE {table} ADD COLUMN qty_unit VARCHAR(10) "
                            f"DEFAULT 'unit' NOT NULL"
                        ))

        for table in ('sales_line', 'pos_item_alias'):
            if table in tables:
                columns = {c['name'] for c in inspector.get_columns(table)}
                if 'item_id' not in columns:
                    with db.engine.begin() as conn:
                        conn.execute(text(
                            f'ALTER TABLE {table} ADD COLUMN item_id INTEGER '
                            f'REFERENCES cost_item(id)'
                        ))

        if 'stock_take_line' in tables:
            columns = {c['name'] for c in inspector.get_columns('stock_take_line')}
            if 'input_method' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        "ALTER TABLE stock_take_line ADD COLUMN input_method "
                        "VARCHAR(20) DEFAULT 'manual' NOT NULL"
                    ))
            if 'transcription' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE stock_take_line ADD COLUMN transcription TEXT'
                    ))
            if 'updated_at' not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE stock_take_line ADD COLUMN updated_at DATETIME'
                    ))

        from cashup.models import DEFAULT_LOCATIONS, Location
        existing = {loc.name for loc in Location.query.all()}
        added = False
        for order, (name, kind) in enumerate(DEFAULT_LOCATIONS):
            if name not in existing:
                db.session.add(Location(name=name, kind=kind, sort_order=order))
                added = True
        if added:
            db.session.commit()

        from cashup.models import CostItem, RequisitionLine, StockTakeLine
        from cashup.recipe_util import set_spirit_ml_count, set_wine_bottle_count
        catalogue_changed = False
        for item in CostItem.query.all():
            old_factor = set_spirit_ml_count(item)
            if old_factor is not None:
                catalogue_changed = True
                for line in StockTakeLine.query.filter_by(item_id=item.id):
                    line.counted = Decimal(line.counted or 0) * old_factor
                for line in RequisitionLine.query.filter_by(item_id=item.id):
                    line.quantity = Decimal(line.quantity or 0) * old_factor
            if set_wine_bottle_count(item):
                catalogue_changed = True
        if catalogue_changed:
            db.session.commit()


def _disable_tip_columns():
    """Turn off tips, CC commission, and pool tips. Settings can turn them back on."""
    with db.engine.begin() as conn:
        row = conn.execute(text(
            'SELECT id, tip_rules_json FROM app_settings LIMIT 1'
        )).fetchone()
        if not row or not row[1]:
            return
        try:
            rules = json.loads(row[1])
        except (TypeError, ValueError, json.JSONDecodeError):
            return
        if not isinstance(rules, list):
            return
        changed = False
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            if rule.get('key') in ('cc_commission', 'pool') and rule.get('enabled'):
                rule['enabled'] = False
                changed = True
        if changed:
            conn.execute(
                text('UPDATE app_settings SET tip_rules_json = :rules WHERE id = :id'),
                {'rules': json.dumps(rules), 'id': row[0]},
            )


def create_app(config_name='development'):
    """Application factory pattern"""
    app = Flask(__name__)

    # Configuration
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///cashup.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['TEMPLATES_AUTO_RELOAD'] = True
    upload_root = Path(app.root_path).parent / 'uploads'
    app.config['UPLOAD_FOLDER'] = str(upload_root)
    app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024  # 32 MB total per request
    upload_root.mkdir(parents=True, exist_ok=True)
    if config_name == 'testing':
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        app.config['SECRET_KEY'] = 'test-secret'
        app.config['UPLOAD_FOLDER'] = str(Path(app.root_path).parent / 'uploads' / 'test')
    
    # Initialize extensions
    db.init_app(app)
    
    # Register blueprints
    from cashup.routes import main_bp, staff_bp, cashup_bp, settings_bp
    from cashup.recipe_routes import recipes_bp
    from cashup.inventory_routes import inventory_bp
    from cashup.stock.routes import stock_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(cashup_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(recipes_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(stock_bp)

    @app.template_filter('qty')
    def qty_filter(value, places=2):
        try:
            amount = float(value)
        except (TypeError, ValueError):
            return ''
        text_value = f'{amount:,.{places}f}'
        if '.' in text_value:
            text_value = text_value.rstrip('0').rstrip('.')
        return '0' if text_value in ('-0', '') else text_value

    @app.context_processor
    def inject_app_settings():
        from cashup.models import AppSettings
        from cashup.settings_util import EUR_TO_SCR, USD_TO_SCR
        settings = AppSettings.get_or_create()
        return {
            'app_settings': settings,
            'currency_symbol': settings.currency_symbol,
            'enabled_tip_rules': settings.enabled_tip_rules(),
            'usd_to_scr': USD_TO_SCR,
            'eur_to_scr': EUR_TO_SCR,
        }

    @app.template_filter('money')
    def money_filter(value):
        from cashup.models import AppSettings
        settings = AppSettings.get_or_create()
        try:
            amount = float(value)
        except (TypeError, ValueError):
            amount = 0.0
        symbol = settings.currency_symbol or ''
        if amount < 0:
            return f'-{symbol}{abs(amount):.2f}'
        return f'{symbol}{amount:.2f}'
    
    _ensure_schema(app)
    
    return app
