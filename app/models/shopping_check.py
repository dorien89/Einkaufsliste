from app import db

class ShoppingCheck(db.Model):
    """Ein abgehakter Artikel ("schon zuhause"), gültig für alle Geräte."""
    __tablename__ = 'shopping_checks'

    key = db.Column(db.String(300), primary_key=True)  # "Name::Einheit"
