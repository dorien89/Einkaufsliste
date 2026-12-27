"""Haushalts-Login: ein gemeinsames Passwort für alle Geräte.

Passwort vergessen? `database/auth.json` löschen und die App neu aufrufen,
dann kann ein neues Passwort festgelegt werden.
"""
import hashlib
import hmac
import json
import os
import secrets
import time

from flask import (Blueprint, current_app, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

bp = Blueprint('auth', __name__)

MIN_PASSWORD_LENGTH = 8
MAX_FAILURES = 5
LOCK_SECONDS = 60
PUBLIC_ENDPOINTS = {'static', 'auth.login', 'auth.setup'}

_failures = {}  # ip -> (Anzahl, Zeitpunkt des letzten Fehlversuchs)


def write_private(path, text):
    """Datei atomar schreiben, nur für den eigenen Benutzer lesbar."""
    tmp = f'{path}.{secrets.token_hex(4)}.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)


def load_secret_key(data_dir):
    if os.environ.get('SECRET_KEY'):
        return os.environ['SECRET_KEY']
    path = os.path.join(data_dir, 'secret.key')
    if not os.path.exists(path):
        write_private(path, secrets.token_hex(32))
    with open(path, encoding='utf-8') as f:
        return f.read().strip()


def _auth_file():
    return os.path.join(current_app.config['DATA_DIR'], 'auth.json')


def _password_hash():
    try:
        with open(_auth_file(), encoding='utf-8') as f:
            return json.load(f)['password_hash']
    except FileNotFoundError:
        return None


def _set_password(password):
    write_private(_auth_file(), json.dumps({'password_hash': generate_password_hash(password)}))


def _fingerprint(password_hash):
    # Ändert sich mit dem Passwort, wodurch alte Anmeldungen ungültig werden
    return hashlib.sha256(password_hash.encode()).hexdigest()


def _log_in():
    session.clear()
    session.permanent = True
    session['auth'] = _fingerprint(_password_hash())


def _is_logged_in(password_hash):
    return hmac.compare_digest(session.get('auth', ''), _fingerprint(password_hash))


def _locked():
    count, last = _failures.get(request.remote_addr, (0, 0))
    if count and time.monotonic() - last > LOCK_SECONDS:
        del _failures[request.remote_addr]
        return False
    return count >= MAX_FAILURES


def _check_password(password):
    if check_password_hash(_password_hash(), password):
        _failures.pop(request.remote_addr, None)
        return True
    count, _ = _failures.get(request.remote_addr, (0, 0))
    _failures[request.remote_addr] = (count + 1, time.monotonic())
    return False


def _safe_next():
    target = request.args.get('next', '')
    # Nur lokale Pfade, keine Weiterleitung auf fremde Seiten
    if target.startswith('/') and not target.startswith('//') \
            and '\\' not in target and target.isprintable():
        return target
    return url_for('main.index')


def _password_error(password, repeat):
    if len(password) < MIN_PASSWORD_LENGTH:
        return f'Das Passwort muss mindestens {MIN_PASSWORD_LENGTH} Zeichen haben.'
    if password != repeat:
        return 'Die Passwörter stimmen nicht überein.'
    return None


@bp.before_app_request
def require_login():
    if request.endpoint in PUBLIC_ENDPOINTS:
        return None
    password_hash = _password_hash()
    if password_hash and _is_logged_in(password_hash):
        return None
    if request.path.startswith('/api/') or request.method not in ('GET', 'HEAD'):
        return jsonify({'error': 'Nicht angemeldet'}), 401
    if not password_hash:
        return redirect(url_for('auth.setup'))
    return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))


@bp.route('/setup', methods=['GET', 'POST'])
def setup():
    if _password_hash():
        return redirect(url_for('auth.login'))
    error = None
    if request.method == 'POST':
        password = request.form.get('password', '')
        error = _password_error(password, request.form.get('repeat', ''))
        if not error:
            _set_password(password)
            _log_in()
            return redirect(url_for('main.index'))
    return render_template('login.html', setup=True, error=error), 400 if error else 200


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if not _password_hash():
        return redirect(url_for('auth.setup'))
    error, status = None, 200
    if request.method == 'POST':
        if _locked():
            error, status = 'Zu viele Fehlversuche. Bitte eine Minute warten.', 429
        elif _check_password(request.form.get('password', '')):
            _log_in()
            return redirect(_safe_next())
        else:
            error, status = 'Falsches Passwort.', 401
    return render_template('login.html', setup=False, error=error), status


@bp.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return redirect(url_for('auth.login'))


@bp.route('/api/auth/password', methods=['POST'])
def change_password():
    data = request.get_json(silent=True) or {}
    if _locked():
        return jsonify({'error': 'Zu viele Fehlversuche. Bitte eine Minute warten.'}), 429
    if not _check_password(data.get('current') or ''):
        return jsonify({'error': 'Das aktuelle Passwort ist falsch.'}), 403
    error = _password_error(data.get('password') or '', data.get('repeat') or '')
    if error:
        return jsonify({'error': error}), 400
    _set_password(data['password'])
    _log_in()
    return jsonify({'success': True})
