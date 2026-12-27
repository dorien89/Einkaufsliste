import os
import json
import asyncio
from flask import Blueprint, jsonify, request, current_app
from app.auth import write_private

bp = Blueprint('bring', __name__, url_prefix='/api/bring')

def _config_file():
    return os.path.join(current_app.config['DATA_DIR'], 'bring_config.json')

def _load_config():
    path = _config_file()
    if not os.path.exists(path):
        return {'email': '', 'password': '', 'list_name': ''}
    os.chmod(path, 0o600)  # auch ältere Dateien absichern
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def _save_config(cfg):
    write_private(_config_file(), json.dumps(cfg, ensure_ascii=False, indent=2))


@bp.route('/config', methods=['GET'])
def get_config():
    cfg = _load_config()
    # Never return the password to the client
    return jsonify({'email': cfg.get('email', ''), 'list_name': cfg.get('list_name', ''),
                    'has_password': bool(cfg.get('password', ''))})


@bp.route('/config', methods=['POST'])
def save_config():
    data = request.get_json(force=True, silent=True) or {}
    cfg = _load_config()
    if 'email' in data:
        cfg['email'] = data['email'].strip()
    if 'list_name' in data:
        cfg['list_name'] = data['list_name'].strip()
    if data.get('password', '').strip():
        cfg['password'] = data['password'].strip()
    _save_config(cfg)
    return jsonify({'success': True})


@bp.route('/push', methods=['POST'])
def push_to_bring():
    try:
        from bring_api import Bring
    except ImportError:
        return jsonify({'error': 'bring-api ist nicht installiert. Bitte `pip install bring-api` ausführen.'}), 500

    cfg = _load_config()
    email = cfg.get('email', '').strip()
    password = cfg.get('password', '').strip()
    list_name = cfg.get('list_name', '').strip()

    if not email or not password:
        return jsonify({'error': 'Bring! E-Mail und Passwort fehlen. Bitte in den Einstellungen eintragen.'}), 400

    # Items come from the request body (sent by the client, already filtered for at-home)
    data = request.get_json() or {}
    items = data.get('items', [])  # [{name, amount, unit}, ...]

    if not items:
        return jsonify({'error': 'Keine Artikel zum Übertragen.'}), 400

    async def _push():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            bring = Bring(session, email, password)
            await bring.login()
            lists_data = await bring.load_lists()
            bring_lists = lists_data.lists if hasattr(lists_data, 'lists') else lists_data.get('lists', [])
            if not bring_lists:
                raise RuntimeError('Keine Bring!-Listen gefunden.')

            def _attr(obj, *keys):
                for k in keys:
                    v = getattr(obj, k, None)
                    if v is not None:
                        return v
                    if isinstance(obj, dict):
                        v = obj.get(k)
                        if v is not None:
                            return v
                return ''

            # Find by name, fall back to first list
            target = next((l for l in bring_lists if _attr(l, 'name').lower() == list_name.lower()), None)
            if target is None:
                target = bring_lists[0]

            list_uuid = _attr(target, 'listUuid', 'list_uuid')

            for item in items:
                name = item['name']
                a = item.get('amount', '')
                u = item.get('unit', '')
                # Format specification like "500 g" or "3 Stück"
                if a and u:
                    try:
                        a_val = float(a)
                        spec = f"{int(a_val) if a_val == int(a_val) else round(a_val, 1)} {u}".strip()
                    except (ValueError, TypeError):
                        spec = f"{a} {u}".strip()
                else:
                    spec = ''
                await bring.save_item(list_uuid, name, spec)

            return _attr(target, 'name') or list_uuid

    try:
        list_name_used = asyncio.run(_push())
        return jsonify({'success': True, 'list': list_name_used, 'count': len(items)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
