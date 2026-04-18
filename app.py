import os
import time
import json
from flask import Flask, render_template, jsonify, request
from dotenv import load_dotenv
import requests
from datetime import datetime, timedelta

load_dotenv()

app = Flask(__name__)

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-key-change-in-production')
app.config['DEBUG'] = os.getenv('DEBUG', 'False').lower() == 'true'

QUOTEX_API_BASE = os.getenv('QUOTEX_API_BASE', 'https://quotex-api.jummuubot.workers.dev/?pairs=')

# License System
LICENSE_KEYS = [k.strip() for k in os.getenv('LICENSE_KEYS', '').split(',') if k.strip()]
LICENSE_EXPIRY_DAYS = int(os.getenv('LICENSE_EXPIRY_DAYS', '30'))
LICENSE_DB_FILE = 'licenses.json'


def load_license_db():
    """Load license database from file"""
    if os.path.exists(LICENSE_DB_FILE):
        with open(LICENSE_DB_FILE, 'r') as f:
            return json.load(f)
    return {}


def save_license_db(db):
    """Save license database to file"""
    with open(LICENSE_DB_FILE, 'w') as f:
        json.dump(db, f, indent=2)


def verify_license(key):
    """Verify a license key and return status"""
    if not key or key.strip() not in LICENSE_KEYS:
        return {'valid': False, 'message': 'Invalid license key'}

    key = key.strip()
    db = load_license_db()

    now = datetime.utcnow()

    if key in db:
        # Existing key - check expiry
        activated = datetime.fromisoformat(db[key]['activated'])
        expires = datetime.fromisoformat(db[key]['expires'])

        if now > expires:
            return {
                'valid': False,
                'message': 'License expired',
                'expired': True,
                'expired_on': db[key]['expires']
            }

        days_left = (expires - now).days
        return {
            'valid': True,
            'message': 'License active',
            'key': key,
            'activated': db[key]['activated'],
            'expires': db[key]['expires'],
            'days_left': days_left
        }
    else:
        # New key - activate now
        activated = now.isoformat()
        expires = (now + timedelta(days=LICENSE_EXPIRY_DAYS)).isoformat()

        db[key] = {
            'activated': activated,
            'expires': expires,
            'status': 'active'
        }
        save_license_db(db)

        return {
            'valid': True,
            'message': 'License activated successfully!',
            'key': key,
            'activated': activated,
            'expires': expires,
            'days_left': LICENSE_EXPIRY_DAYS
        }

# ALL YOUR PAIRS
PAIR_MAP = {
    'USDBDT_otc': 'USD/BDT (OTC)',
    'USDBRL_otc': 'BRL/USD (OTC)',
    'USDPKR_otc': 'USD/PKR (OTC)',
    'USDINR_otc': 'USD/INR (OTC)',
    'USDARS_otc': 'USD/ARS (OTC)',
    'USDPHP_otc': 'USD/PHP (OTC)',
    'USDMXN_otc': 'USD/MXN (OTC)',
    'USDCOP_otc': 'USD/COP (OTC)',
    'USDEGP_otc': 'USD/EGP (OTC)',
    'USDTRY_otc': 'USD/TRY (OTC)',
    'USDDZD_otc': 'USD/DZD (OTC)',
    'USDIDR_otc': 'USD/IDR (OTC)',
    'USDZAR_otc': 'USD/ZAR (OTC)',
    'USDNGN_otc': 'USD/NGN (OTC)',
}


def get_current_bd_time():
    """Get current Bangladesh time (UTC+6)"""
    return datetime.utcnow() + timedelta(hours=6)


def parse_accuracy(acc_str):
    """Parse accuracy string like '95%' to integer 95"""
    try:
        return int(str(acc_str).replace('%', '').strip())
    except (ValueError, TypeError):
        return 0


def get_next_signal(pair, min_accuracy=0):
    """Get the NEXT upcoming signal from API based on current BD time"""
    api_url = f"{QUOTEX_API_BASE}{pair}"

    try:
        response = requests.get(api_url, timeout=10)
        data = response.json()

        if data.get('status') != 'success' or not data.get('signals'):
            print(f"API error for {pair}")
            return None

        signals = data['signals']
        current_time = get_current_bd_time()
        current_minutes = current_time.hour * 60 + current_time.minute

        print(f"Current BD Time: {current_time.strftime('%H:%M')} (minutes: {current_minutes})")
        if min_accuracy > 0:
            print(f"Min accuracy filter: {min_accuracy}%")

        # Find all future signals (after current time)
        future_signals = []
        for sig in signals:
            if 'time' in sig:
                try:
                    h, m = map(int, sig['time'].split(':'))
                    sig_minutes = h * 60 + m
                    if sig_minutes > current_minutes:
                        # Apply accuracy filter
                        sig_accuracy = parse_accuracy(sig.get('accuracy', '0'))
                        if sig_accuracy >= min_accuracy:
                            future_signals.append({
                                'signal': sig,
                                'minutes': sig_minutes,
                                'time': sig['time']
                            })
                except:
                    continue

        # Sort by time
        future_signals.sort(key=lambda x: x['minutes'])

        if future_signals:
            next_sig = future_signals[0]['signal']
            print(f"Next signal: {future_signals[0]['time']} - {next_sig.get('direction')} ({next_sig.get('accuracy')})")
            return next_sig

        # If no future signals today, check tomorrow's signals with filter
        if signals:
            for sig in signals:
                sig_accuracy = parse_accuracy(sig.get('accuracy', '0'))
                if sig_accuracy >= min_accuracy:
                    print(f"No more today, showing first tomorrow: {sig.get('time')}")
                    return sig

        if min_accuracy > 0:
            print(f"No signals found with accuracy >= {min_accuracy}%")

        return None

    except Exception as e:
        print(f"API Error: {e}")
        return None


@app.route('/')
def index():
    """Home page"""
    return render_template('index.html')


@app.route('/api/verify-license', methods=['POST'])
def api_verify_license():
    """Verify a license key"""
    try:
        data = request.get_json()
        key = data.get('key', '').strip()

        if not key:
            return jsonify({'valid': False, 'message': 'Please enter a license key'}), 400

        result = verify_license(key)

        if result['valid']:
            return jsonify(result)
        else:
            return jsonify(result), 403

    except Exception as e:
        print(f"License Error: {e}")
        return jsonify({'valid': False, 'message': 'License verification failed'}), 500


@app.route('/health')
def health():
    """Health check endpoint"""
    current = get_current_bd_time()
    return jsonify({
        'status': 'ok',
        'current_time': current.strftime('%H:%M:%S'),
        'pairs': len(PAIR_MAP),
        'timezone': 'UTC+6 (Bangladesh Time)'
    })


@app.route('/api/generate-signal', methods=['POST'])
def generate_signal():
    """Get next real signal from API"""
    try:
        data = request.get_json()
        pair = data.get('pair')
        license_key = data.get('license_key', '').strip()

        # Verify license
        if not license_key:
            return jsonify({'status': 'error', 'message': 'License key required'}), 403

        license_result = verify_license(license_key)
        if not license_result['valid']:
            return jsonify({'status': 'error', 'message': license_result['message']}), 403

        if not pair:
            return jsonify({'status': 'error', 'message': 'No pair selected'}), 400

        # Get minimum accuracy filter (default 0 = no filter)
        min_accuracy = int(data.get('min_accuracy', 0))
        if min_accuracy < 0 or min_accuracy > 100:
            min_accuracy = 0

        # Get next signal from API
        signal = get_next_signal(pair, min_accuracy=min_accuracy)

        if not signal:
            msg = f'No signals with accuracy ≥ {min_accuracy}%' if min_accuracy > 0 else 'No signals available'
            return jsonify({'status': 'error', 'message': msg}), 404

        current = get_current_bd_time()

        response = jsonify({
            'status': 'success',
            'signal': {
                'time': signal.get('time', '--:--'),
                'direction': signal.get('direction', 'CALL'),
                'duration': signal.get('duration', 'M1'),
                'martingale': signal.get('martingale', 'MG1'),
                'accuracy': signal.get('accuracy', '--'),
                'pair': PAIR_MAP.get(pair, pair.replace('_otc', '').replace('_', '/'))
            },
            'current_time': current.strftime('%H:%M')
        })

        # Prevent any caching
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'

        return response

    except Exception as e:
        print(f"Error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/backtest', methods=['POST'])
def backtest():
    """Get past signals (backtest) for a pair"""
    try:
        data = request.get_json()
        pair = data.get('pair')
        license_key = data.get('license_key', '').strip()
        min_accuracy = int(data.get('min_accuracy', 0))

        # Verify license
        if not license_key:
            return jsonify({'status': 'error', 'message': 'License key required'}), 403
        license_result = verify_license(license_key)
        if not license_result['valid']:
            return jsonify({'status': 'error', 'message': license_result['message']}), 403

        if not pair:
            return jsonify({'status': 'error', 'message': 'No pair selected'}), 400

        if min_accuracy < 0 or min_accuracy > 100:
            min_accuracy = 0

        api_url = f"{QUOTEX_API_BASE}{pair}"
        response = requests.get(api_url, timeout=10)
        api_data = response.json()

        if api_data.get('status') != 'success' or not api_data.get('signals'):
            return jsonify({'status': 'error', 'message': 'No signals available'}), 404

        signals = api_data['signals']
        current_time = get_current_bd_time()
        current_minutes = current_time.hour * 60 + current_time.minute

        past_signals = []
        total_call = 0
        total_put = 0
        high_accuracy = 0  # >= 90%

        for sig in signals:
            if 'time' not in sig:
                continue
            try:
                h, m = map(int, sig['time'].split(':'))
                sig_minutes = h * 60 + m
            except:
                continue

            if sig_minutes >= current_minutes:
                continue

            sig_accuracy = parse_accuracy(sig.get('accuracy', '0'))
            if sig_accuracy < min_accuracy:
                continue

            direction = sig.get('direction', 'CALL').upper()
            if direction in ('UP', 'CALL'):
                direction = 'CALL'
                total_call += 1
            else:
                direction = 'PUT'
                total_put += 1

            if sig_accuracy >= 90:
                high_accuracy += 1

            past_signals.append({
                'time': sig.get('time', '--:--'),
                'direction': direction,
                'duration': sig.get('duration', 'M1'),
                'martingale': sig.get('martingale', 'MG1'),
                'accuracy': sig.get('accuracy', '--'),
            })

        total = len(past_signals)
        avg_accuracy = 0
        if total > 0:
            acc_values = [parse_accuracy(s['accuracy']) for s in past_signals]
            acc_values = [a for a in acc_values if a > 0]
            avg_accuracy = round(sum(acc_values) / len(acc_values), 1) if acc_values else 0

        resp = jsonify({
            'status': 'success',
            'pair': PAIR_MAP.get(pair, pair.replace('_otc', '').replace('_', '/')),
            'current_time': current_time.strftime('%H:%M'),
            'signals': past_signals,
            'summary': {
                'total': total,
                'call': total_call,
                'put': total_put,
                'high_accuracy': high_accuracy,
                'avg_accuracy': avg_accuracy,
            }
        })
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        resp.headers['Pragma'] = 'no-cache'
        return resp

    except Exception as e:
        print(f"Backtest Error: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/status')
def status():
    """API status endpoint"""
    current = get_current_bd_time()
    current_min = current.hour * 60 + current.minute

    # Test API connection
    api_connected = False
    signals_count = 0
    try:
        r = requests.get(f"{QUOTEX_API_BASE}USDBDT_otc", timeout=5)
        if r.status_code == 200:
            api_connected = True
            signals_count = len(r.json().get('signals', []))
    except:
        pass

    return jsonify({
        'status': 'running',
        'current_time': current.strftime('%H:%M:%S'),
        'current_minutes': current_min,
        'api_connected': api_connected,
        'signals_count': signals_count,
        'pairs': len(PAIR_MAP)
    })


@app.route('/api/pairs')
def get_pairs():
    """Return all trading pairs"""
    return jsonify({
        'status': 'success',
        'pairs': PAIR_MAP,
        'count': len(PAIR_MAP)
    })


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    current = get_current_bd_time()

    print("=" * 60)
    print("🚀 TALHA SIGNAL BOT - READY")
    print("=" * 60)
    print(f"Current BD Time: {current.strftime('%H:%M:%S')}")
    print(f"Pairs Loaded: {len(PAIR_MAP)}")
    print(f"License Keys: {len(LICENSE_KEYS)} loaded")
    print(f"License Expiry: {LICENSE_EXPIRY_DAYS} days")
    print(f"API Endpoint: {QUOTEX_API_BASE}")
    print("=" * 60)

    app.run(host='0.0.0.0', port=port, debug=app.config['DEBUG'])
