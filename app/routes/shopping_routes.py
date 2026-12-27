# app/routes/shopping_routes.py
from flask import Blueprint, render_template
from app import db
from app.models.shopping_check import ShoppingCheck
from app.routes.api_routes import get_shopping_list, _cleanup_past_shopping_list

bp = Blueprint('shopping-list', __name__, url_prefix='/shopping-list')

@bp.route('/', methods=['GET'])
def view_shopping_list():
    _cleanup_past_shopping_list()
    db.session.commit()
    result = get_shopping_list()
    response = result[0] if isinstance(result, tuple) else result
    data = response.get_json()

    if data.get('success'):
        # Drop ticks of items that left the list, otherwise they would
        # come back already ticked when the item is added again later
        ingredients = data['ingredients']
        orphaned = set(data['checked']) - {f"{i['name']}::{i['unit']}" for i in ingredients}
        for key in orphaned:
            ShoppingCheck.query.filter_by(key=key).delete()
        db.session.commit()
        checked = [k for k in data['checked'] if k not in orphaned]
        return render_template('shopping_list.html', ingredients=ingredients, checked=checked, stores=data['stores'])
    else:
        return render_template('shopping_list.html', error=data.get('error', 'Unknown error'))