import json

from app import db

# Supermarkt-Kategorien in Standard-Reihenfolge, einzige Quelle für die ganze App
SHOP_CATEGORIES = [
    'Obst & Gemüse', 'Fleisch & Fisch', 'Milch & Käse', 'Brot & Backwaren', 'Tiefkühl',
    'Konserven & Fertiggerichte', 'Nudeln, Reis & Hülsenfrüchte', 'Öle & Gewürze',
    'Getränke', 'Sonstiges'
]

DEFAULT_STORES = ['Edeka', 'Lidl']


class Store(db.Model):
    """Ein Laden mit eigener Kategorien-Reihenfolge (Laufweg)."""
    __tablename__ = 'stores'

    id             = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name           = db.Column(db.String(100), nullable=False, unique=True)
    category_order = db.Column(db.Text, nullable=True)  # JSON-Liste, NULL = Standard

    @property
    def categories(self):
        saved = json.loads(self.category_order) if self.category_order else []
        # Später hinzugekommene Kategorien fehlen in der gespeicherten Liste: anhängen
        return [c for c in saved if c in SHOP_CATEGORIES] + \
               [c for c in SHOP_CATEGORIES if c not in saved]

    @categories.setter
    def categories(self, value):
        self.category_order = None if value in (None, SHOP_CATEGORIES) \
            else json.dumps(value, ensure_ascii=False)

    def to_dict(self):
        return {'id': self.id, 'name': self.name, 'categories': self.categories}

    @classmethod
    def all(cls):
        return cls.query.order_by(cls.id).all()

    @classmethod
    def seed(cls):
        if cls.query.count() == 0:
            db.session.add_all([cls(name=n) for n in DEFAULT_STORES])
            db.session.commit()
