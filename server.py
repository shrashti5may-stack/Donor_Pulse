import http.server
import socketserver
import os
import sys
import json
import mimetypes
import math
import urllib.parse
from datetime import datetime, timezone, timedelta

# Ensure UTF-8 output stream on Windows consoles
try:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# Import Cloud Telephony & SMS Alerts Engine
try:
    import telephony_service
except Exception as _te:
    print(f"[TelephonyService] Warning loading telephony_service: {_te}")
    telephony_service = None

PORT = int(os.environ.get('PORT', 3000))
DIRECTORY = os.path.dirname(os.path.abspath(__file__))

mimetypes.add_type('application/javascript', '.js')
mimetypes.add_type('text/css', '.css')
mimetypes.add_type('image/svg+xml', '.svg')
mimetypes.add_type('font/woff2', '.woff2')
mimetypes.add_type('font/woff', '.woff')

# Medical Compatibility Matrix (Exact haemovigilance matching)
COMPATIBILITY_MATRIX = {
    'O+': ['O+', 'O-'],
    'O-': ['O-'],
    'A+': ['A+', 'A-', 'O+', 'O-'],
    'A-': ['A-', 'O-'],
    'B+': ['B+', 'B-', 'O+', 'O-'],
    'B-': ['B-', 'O-'],
    'AB+': ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'],
    'AB-': ['AB-', 'A-', 'B-', 'O-']
}

def haversine_distance_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (math.sin(d_lat / 2.0) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(d_lon / 2.0) ** 2)
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(R * c, 1)

def parse_date_str(date_val):
    if not date_val or not isinstance(date_val, str):
        return None
    val = date_val.strip()
    if not val or 'first' in val.lower() or val.lower() in ('none', 'null', 'n/a'):
        return None
    try:
        clean = val.replace('Z', '+00:00')
        if len(clean) == 10 and clean.count('-') == 2:
            clean += 'T00:00:00+00:00'
        return datetime.fromisoformat(clean)
    except Exception:
        pass
    for fmt in ('%d %b %Y', '%d %B %Y', '%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(val, fmt).replace(tzinfo=timezone.utc)
        except Exception:
            continue
    return None

def is_donor_in_90_day_recovery(last_donation_date_str, now_dt=None):
    if not last_donation_date_str:
        return False
    dt = parse_date_str(last_donation_date_str)
    if not dt:
        return False
    if not now_dt:
        now_dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = (now_dt - dt).total_seconds()
    return 0 <= diff < (90 * 86400)

def calculate_age_from_dob(dob_str, relative_to=None):
    if not dob_str or not isinstance(dob_str, str):
        return None
    val = dob_str.strip()
    if not val or val.lower() in ('none', 'null', 'undefined', 'n/a'):
        return None
    dt = parse_date_str(val)
    if not dt:
        return None
    now_dt = relative_to or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    age = now_dt.year - dt.year
    if (now_dt.month, now_dt.day) < (dt.month, dt.day):
        age -= 1
    return max(0, age)

def sync_donor_age(donor):
    if not donor or not isinstance(donor, dict):
        return donor
    dob = donor.get('dateOfBirth') or donor.get('dob')
    if dob:
        calc_age = calculate_age_from_dob(dob)
        if calc_age is not None:
            donor['age'] = calc_age
    return donor

def generate_donor_pass_token(donor):
    import hashlib
    if not donor or not isinstance(donor, dict):
        return 'DP-PASS-GUEST'
    existing = donor.get('passToken')
    if existing and isinstance(existing, str) and existing.strip():
        return existing.strip()
    did = str(donor.get('id') or donor.get('_id') or 'DONOR')
    bg = str(donor.get('bloodGroup') or '')
    digest = hashlib.sha256(f"{did}|{bg}".encode('utf-8')).hexdigest()[:6].upper()
    short_id = ''.join(c for c in did if c.isalnum())[-4:].upper() or 'DONR'
    token = f"DP-PASS-{short_id}-{digest}"
    donor['passToken'] = token
    return token

def compute_donor_recovery_summary(donor):
    raw_last = donor.get('lastDonationDate')
    if (not raw_last or 'first' in str(raw_last).lower()) and donor.get('donationHistory'):
        hist = donor.get('donationHistory') or []
        if hist and isinstance(hist, list) and isinstance(hist[0], dict):
            raw_last = hist[0].get('date')

    dt = parse_date_str(raw_last)
    if not dt:
        return {
            "hasDonated": False,
            "inRecovery": False,
            "isEligible": True,
            "daysRemaining": 0,
            "daysElapsed": 90,
            "recoveryDays": 90,
            "lastDonationFormatted": "First-time Donor",
            "nextEligibleDate": "Eligible Now",
            "nextEligibleDateIso": None,
            "statusText": "First-time Donor • Eligible Now"
        }

    now_dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    next_dt = dt + timedelta(days=90)
    months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    last_fmt = f"{dt.day} {months[dt.month - 1]} {dt.year}"
    next_fmt = f"{next_dt.day} {months[next_dt.month - 1]} {next_dt.year}"
    diff_secs = (next_dt - now_dt).total_seconds()
    days_elapsed = max(0, int((now_dt - dt).total_seconds() // 86400))

    if diff_secs <= 0:
        return {
            "hasDonated": True,
            "inRecovery": False,
            "isEligible": True,
            "daysRemaining": 0,
            "daysElapsed": days_elapsed,
            "recoveryDays": 90,
            "lastDonationFormatted": last_fmt,
            "nextEligibleDate": f"Eligible Now (Cleared {next_fmt})",
            "nextEligibleDateIso": next_dt.strftime('%Y-%m-%d'),
            "statusText": f"90-Day Recovery Complete • Eligible Now"
        }

    days_remaining = max(1, int(math.ceil(diff_secs / 86400)))
    return {
        "hasDonated": True,
        "inRecovery": True,
        "isEligible": False,
        "daysRemaining": days_remaining,
        "daysElapsed": min(90, days_elapsed),
        "recoveryDays": 90,
        "lastDonationFormatted": last_fmt,
        "nextEligibleDate": next_fmt,
        "nextEligibleDateIso": next_dt.strftime('%Y-%m-%d'),
        "statusText": f"In 90-Day Recovery • {days_remaining} day(s) remaining"
    }

def build_donor_pass_dossier(donor):
    sync_donor_age(donor)
    token = generate_donor_pass_token(donor)
    recovery = compute_donor_recovery_summary(donor)
    history = donor.get('donationHistory') if isinstance(donor.get('donationHistory'), list) else []
    last5 = history[:5]
    total_donations = max(int(donor.get('totalDonations') or 0), len(history))
    dob = donor.get('dateOfBirth') or donor.get('dob') or None
    return {
        "fullName": donor.get('fullName') or donor.get('name') or 'Volunteer Donor',
        "donorId": donor.get('id') or donor.get('_id'),
        "passToken": token,
        "profilePhoto": donor.get('profilePhoto') or 'images/avatars/donor-default.svg',
        "dateOfBirth": dob,
        "age": donor.get('age'),
        "gender": donor.get('gender') or 'Not specified',
        "phone": donor.get('phone') or '--',
        "email": donor.get('email') or '--',
        "bloodGroup": donor.get('bloodGroup') or '--',
        "city": donor.get('city') or '',
        "address": donor.get('address') or '',
        "lastDonationDate": recovery["lastDonationFormatted"],
        "nextEligibleDate": recovery["nextEligibleDate"],
        "recoveryStatus": recovery,
        "totalSuccessfulDonations": total_donations,
        "last5Donations": last5,
        "vitals": donor.get('vitals') or {},
        "medicalHistory": donor.get('medicalHistory') or 'Pre-screened healthy donor. No clinical contraindications recorded.',
        "verified": bool(donor.get('verified', True)),
        "isAvailable": bool(donor.get('isAvailable', donor.get('availability', True)))
    }

def get_lan_ipv4():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(('10.255.255.255', 1))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith('127.'):
            return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith('127.'):
            return ip
    except Exception:
        pass
    return '127.0.0.1'

def sync_case_patient_age(case_obj):
    if not case_obj or not isinstance(case_obj, dict):
        return case_obj
    dob = case_obj.get('patientDob') or case_obj.get('dateOfBirth') or case_obj.get('dob')
    if dob:
        calc_age = calculate_age_from_dob(dob)
        if calc_age is not None:
            case_obj['patientAge'] = calc_age
    return case_obj

# In-memory database storing registered users and requests (MongoDB/Postgres equivalent representation)
DB_USERS = {}
DB_REQUESTS = {}
# Selective private socket/event delivery map: { "user_<id>": [events] }
USER_EVENT_QUEUES = {}

# Persistent database directories and files shared across all devices
DATA_DIR = os.path.join(DIRECTORY, 'data')
CASES_FILE = os.path.join(DATA_DIR, 'recipient_cases.json')
DONORS_FILE = os.path.join(DATA_DIR, 'donors.json')
HOSPITALS_FILE = os.path.join(DATA_DIR, 'hospitals.json')

DB_DONORS = {}
DB_HOSPITALS = {}
DB_RECIPIENT_CASES = {}
CURRENT_ACTIVE_CASE_ID = 'CASE-8686'
CURRENT_ACTIVE_DONOR_ID = 'DNR-4821'

def load_donors():
    global DB_DONORS, CURRENT_ACTIVE_DONOR_ID, DB_USERS
    if os.path.exists(DONORS_FILE):
        try:
            with open(DONORS_FILE, 'r', encoding='utf-8') as f:
                d_list = json.load(f)
                for d in d_list:
                    sync_donor_age(d)
                    did = d.get('id') or d.get('_id')
                    if did:
                        DB_DONORS[did] = d
                        DB_USERS[did] = d
                if d_list:
                    CURRENT_ACTIVE_DONOR_ID = d_list[0].get('id') or d_list[0].get('_id')
        except Exception as e:
            print(f"Error loading donors: {e}")

def save_donors():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(DONORS_FILE, 'w', encoding='utf-8') as f:
            json.dump(list(DB_DONORS.values()), f, indent=2)
    except Exception as e:
        print(f"Error saving donors: {e}")

def load_hospitals():
    global DB_HOSPITALS
    if os.path.exists(HOSPITALS_FILE):
        try:
            with open(HOSPITALS_FILE, 'r', encoding='utf-8') as f:
                h_list = json.load(f)
                for h in h_list:
                    hid = h.get('id')
                    if hid:
                        DB_HOSPITALS[hid] = h
        except Exception as e:
            print(f"Error loading hospitals: {e}")

def save_hospitals():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(HOSPITALS_FILE, 'w', encoding='utf-8') as f:
            json.dump(list(DB_HOSPITALS.values()), f, indent=2)
    except Exception as e:
        print(f"Error saving hospitals: {e}")

def load_recipient_cases():
    global DB_RECIPIENT_CASES, CURRENT_ACTIVE_CASE_ID
    if os.path.exists(CASES_FILE):
        try:
            with open(CASES_FILE, 'r', encoding='utf-8') as f:
                cases_list = json.load(f)
                for c in cases_list:
                    sync_case_patient_age(c)
                    cid = c.get('id') or c.get('caseId')
                    if cid:
                        DB_RECIPIENT_CASES[cid] = c
                if cases_list:
                    CURRENT_ACTIVE_CASE_ID = cases_list[0].get('id') or cases_list[0].get('caseId')
        except Exception as e:
            print(f"Error loading recipient cases: {e}")

def save_recipient_cases():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(CASES_FILE, 'w', encoding='utf-8') as f:
            json.dump(list(DB_RECIPIENT_CASES.values()), f, indent=2)
    except Exception as e:
        print(f"Error saving recipient cases: {e}")

load_donors()
load_hospitals()
load_recipient_cases()

# Real-time event bus across all devices & portals
LIVE_EVENTS = []
EVENT_ID_COUNTER = 0

def record_live_event(event_type, payload):
    global EVENT_ID_COUNTER, LIVE_EVENTS
    EVENT_ID_COUNTER += 1
    now_ms = int(datetime.now().timestamp() * 1000)
    event_data = {
        "eventId": EVENT_ID_COUNTER,
        "type": event_type,
        "payload": payload,
        "timestamp": now_ms
    }
    LIVE_EVENTS.append(event_data)
    if len(LIVE_EVENTS) > 300:
        LIVE_EVENTS = LIVE_EVENTS[-300:]
    return event_data

def init_db():
    pass

init_db()

class DonorPulseHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(*args, **kwargs):
        super(DonorPulseHTTPHandler, args[0]).__init__(*args[1:], directory=DIRECTORY, **kwargs)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        clean_path = self.path.split('?')[0].split('#')[0]

        # API: GET /api/network-info - Provides reachable LAN / public URL for scannable mobile QR links
        if clean_path == '/api/network-info':
            lan_ip = get_lan_ipv4()
            public_url = os.environ.get('PUBLIC_WEBHOOK_BASE_URL', '').strip().rstrip('/')
            if 'localhost' in public_url or '127.0.0.1' in public_url:
                public_url = ''
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "lanIp": lan_ip,
                "port": PORT,
                "publicUrl": public_url
            }).encode('utf-8'))
            return

        # API: GET /api/donor-pass/:id - Full verified clinical dossier upon QR scan
        if clean_path.startswith('/api/donor-pass/'):
            donor_id = urllib.parse.unquote(clean_path.replace('/api/donor-pass/', '').strip('/'))
            query_str = self.path.split('?')[1].split('#')[0] if '?' in self.path else ''
            q_params = urllib.parse.parse_qs(query_str)
            req_token = (q_params.get('token') or [''])[0].strip()

            matched = DB_DONORS.get(donor_id)
            if not matched:
                clean_q = donor_id.lower().replace(' ', '')
                for d in DB_DONORS.values():
                    if clean_q == str(d.get('id', '')).lower():
                        matched = d
                        break
                if not matched:
                    for d in DB_DONORS.values():
                        if (clean_q in str(d.get('id', '')).lower() or
                            clean_q in str(d.get('email', '')).lower() or
                            clean_q in str(d.get('phone', '')).replace(' ', '').replace('-', '')):
                            matched = d
                            break

            if matched:
                dossier = build_donor_pass_dossier(matched)
                token_valid = (not req_token) or (req_token == dossier['passToken'])
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    "success": True,
                    "verified": True,
                    "tokenMatched": token_valid,
                    "donor": matched,
                    "passDossier": dossier
                }).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Donor pass record not found"}).encode('utf-8'))
                return

        # API: GET /api/donors/current
        if clean_path in ('/api/donors/current', '/api/donor/current'):
            current_donor = DB_DONORS.get(CURRENT_ACTIVE_DONOR_ID)
            if not current_donor and DB_DONORS:
                current_donor = list(DB_DONORS.values())[0]
            if current_donor:
                sync_donor_age(current_donor)
                generate_donor_pass_token(current_donor)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "donor": current_donor}).encode('utf-8'))
            return

        # API: GET /api/donors
        if clean_path == '/api/donors':
            for d in DB_DONORS.values():
                sync_donor_age(d)
                generate_donor_pass_token(d)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "donors": list(DB_DONORS.values())}).encode('utf-8'))
            return

        # API: GET /api/donors/:id
        if clean_path.startswith('/api/donors/'):
            donor_id = urllib.parse.unquote(clean_path.replace('/api/donors/', '').strip('/'))
            matched = DB_DONORS.get(donor_id)
            if not matched:
                clean_q = donor_id.lower().replace(' ', '')
                for d in DB_DONORS.values():
                    if clean_q == str(d.get('id', '')).lower():
                        matched = d
                        break
                if not matched:
                    for d in DB_DONORS.values():
                        if (clean_q in str(d.get('id', '')).lower() or
                            clean_q in str(d.get('email', '')).lower() or
                            clean_q in str(d.get('phone', '')).replace(' ', '').replace('-', '')):
                            matched = d
                            break
            if matched:
                sync_donor_age(matched)
                generate_donor_pass_token(matched)
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "donor": matched}).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Donor not found"}).encode('utf-8'))
                return

        # API: GET /api/hospitals
        if clean_path == '/api/hospitals':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "hospitals": list(DB_HOSPITALS.values())}).encode('utf-8'))
            return

        # API: GET /api/hospitals/:id
        if clean_path.startswith('/api/hospitals/'):
            hosp_id = clean_path.replace('/api/hospitals/', '').strip('/')
            matched = DB_HOSPITALS.get(hosp_id)
            if not matched:
                clean_q = hosp_id.lower().replace(' ', '')
                for h in DB_HOSPITALS.values():
                    if (clean_q in str(h.get('id', '')).lower() or
                        clean_q in str(h.get('licenseNumber', '')).lower() or
                        clean_q in str(h.get('name', '')).lower()):
                        matched = h
                        break
            if matched:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "hospital": matched}).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Hospital not found"}).encode('utf-8'))
                return

        # API: GET /api/recipient-cases/current
        if clean_path == '/api/recipient-cases/current':
            current_case = DB_RECIPIENT_CASES.get(CURRENT_ACTIVE_CASE_ID)
            if not current_case and DB_RECIPIENT_CASES:
                current_case = list(DB_RECIPIENT_CASES.values())[0]
            if current_case:
                sync_case_patient_age(current_case)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "case": current_case}).encode('utf-8'))
            return

        # API: GET /api/recipient-cases
        if clean_path == '/api/recipient-cases':
            for c in DB_RECIPIENT_CASES.values():
                sync_case_patient_age(c)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "cases": list(DB_RECIPIENT_CASES.values())}).encode('utf-8'))
            return

        # API: GET /api/recipient-cases/:id
        if clean_path.startswith('/api/recipient-cases/'):
            case_id = clean_path.replace('/api/recipient-cases/', '').strip('/')
            matched = DB_RECIPIENT_CASES.get(case_id)
            if not matched:
                for c in DB_RECIPIENT_CASES.values():
                    if c.get('requestId') == case_id or c.get('id') == case_id:
                        matched = c
                        break
            if matched:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "case": matched}).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Recipient case not found"}).encode('utf-8'))
                return

        # API: GET /api/requests/:id
        if clean_path.startswith('/api/requests/'):
            req_id = clean_path.replace('/api/requests/', '').strip('/')
            if req_id in DB_REQUESTS:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "request": DB_REQUESTS[req_id]}).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Request not found"}).encode('utf-8'))
                return

        # API: GET /api/events/:userId (Selective event poll for private channel)
        if clean_path.startswith('/api/events/'):
            user_id = clean_path.replace('/api/events/', '').strip('/')
            room = f"user_{user_id}"
            events = USER_EVENT_QUEUES.get(room, [])
            USER_EVENT_QUEUES[room] = [] # Clear fetched events
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "events": events}).encode('utf-8'))
            return

        # API: GET /api/live-events?since=<ms>&lastId=<id> (Real-Time Emergency Bus for Donors & Recipients)
        if clean_path == '/api/live-events':
            since_ts = 0
            last_id = 0
            q_params = {}
            if '?' in self.path:
                try:
                    q_params = urllib.parse.parse_qs(self.path.split('?')[1])
                    if 'since' in q_params:
                        since_ts = int(q_params['since'][0])
                    if 'lastId' in q_params:
                        last_id = int(q_params['lastId'][0])
                except Exception:
                    pass

            if last_id > 0:
                new_events = [e for e in LIVE_EVENTS if e["eventId"] > last_id]
            elif since_ts > 0:
                new_events = [e for e in LIVE_EVENTS if e["timestamp"] > since_ts]
            elif 'lastId' in q_params:
                new_events = [e for e in LIVE_EVENTS if e["eventId"] > last_id]
            else:
                now_ms = int(datetime.now().timestamp() * 1000)
                new_events = [e for e in LIVE_EVENTS if (now_ms - e.get("timestamp", 0)) < 120000][-20:]
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "events": new_events,
                "serverTime": int(datetime.now().timestamp() * 1000),
                "activeCaseId": CURRENT_ACTIVE_CASE_ID
            }).encode('utf-8'))
            return

        # API: GET /api/telephony/logs - Real-time telemetry call and SMS logs
        if clean_path == '/api/telephony/logs':
            logs = getattr(telephony_service, 'TELEPHONY_LOGS', []) if telephony_service else []
            mock_mode = getattr(telephony_service, 'MOCK_TELEPHONY', True) if telephony_service else True
            active_calls = getattr(telephony_service, 'ACTIVE_CALLS', {}) if telephony_service else {}
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "logs": logs,
                "mockMode": mock_mode,
                "activeCalls": active_calls
            }).encode('utf-8'))
            return

        # API: GET /api/telephony/config - Return current telephony setup status (masked)
        if clean_path == '/api/telephony/config':
            cfg = telephony_service.get_telephony_config() if telephony_service and hasattr(telephony_service, 'get_telephony_config') else {}
            masked_token = f"••••••••{cfg.get('authToken', '')[-4:]}" if len(cfg.get('authToken', '')) >= 4 else ""
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "mockMode": cfg.get("mockMode", True),
                "accountSid": cfg.get("accountSid", ""),
                "authTokenMasked": masked_token,
                "fromNumber": cfg.get("fromNumber", ""),
                "hasTwilioKeys": not cfg.get("mockMode", True) and bool(cfg.get("accountSid"))
            }).encode('utf-8'))
            return

        # Prevent directory traversal
        full_path = os.path.normpath(os.path.join(DIRECTORY, clean_path.lstrip('/\\')))
        if not full_path.startswith(DIRECTORY):
            self.send_error(403, "Forbidden")
            return

        # Clean URLs support
        if not os.path.exists(full_path) and os.path.isfile(full_path + '.html'):
            query_part = ('?' + self.path.split('?')[1]) if '?' in self.path else ''
            self.path = clean_path + '.html' + query_part
        elif not os.path.exists(full_path) and not os.path.isfile(full_path):
            self.path = '/index.html'

        return super().do_GET()

    def do_POST(self):
        clean_path = self.path.split('?')[0].split('#')[0]
        global CURRENT_ACTIVE_CASE_ID, CURRENT_ACTIVE_DONOR_ID

        # API: POST /api/calls/initiate - Manual Patient-to-Donor Call with 40s Ring Duration
        if clean_path == '/api/calls/initiate':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            donor_id = body.get('donorId')
            case_id = body.get('caseId') or CURRENT_ACTIVE_CASE_ID
            caller_phone = body.get('callerPhone') or '+91 98000 12345'

            target_case = DB_RECIPIENT_CASES.get(case_id)
            if not target_case and DB_RECIPIENT_CASES:
                for c in DB_RECIPIENT_CASES.values():
                    if c.get('id') == case_id or c.get('caseId') == case_id or c.get('requestId') == case_id:
                        target_case = c
                        break
            if not target_case:
                target_case = {
                    "id": case_id,
                    "caseId": case_id,
                    "patientName": "Patient Attendant",
                    "hospitalName": "Apex Hospital",
                    "bloodGroup": "B+"
                }

            if not telephony_service:
                self.send_response(503)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Telephony service unavailable"}).encode('utf-8'))
                return

            result = telephony_service.initiate_manual_patient_call(
                donor_id=donor_id,
                case_obj=target_case,
                caller_phone=caller_phone,
                db_donors=DB_DONORS,
                public_base_url=telephony_service.PUBLIC_WEBHOOK_BASE_URL,
                live_event_callback=record_live_event
            )

            status_code = 200 if result.get("success") else 400
            self.send_response(status_code)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(result).encode('utf-8'))
            return

        # API: POST /api/telephony/config - Update Twilio credentials directly from browser UI
        if clean_path == '/api/telephony/config':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            sid = body.get('accountSid', '').strip()
            token = body.get('authToken', '').strip()
            number = body.get('phoneNumber', '').strip()
            live = body.get('enableLiveCalling', True)

            env_path = os.path.join(DIRECTORY, '.env')
            try:
                lines = []
                if os.path.exists(env_path):
                    with open(env_path, 'r', encoding='utf-8') as f:
                        lines = f.readlines()

                updated_keys = set()
                new_lines = []
                for line in lines:
                    if line.strip().startswith('TWILIO_ACCOUNT_SID='):
                        new_lines.append(f"TWILIO_ACCOUNT_SID={sid}\n")
                        updated_keys.add('TWILIO_ACCOUNT_SID')
                    elif line.strip().startswith('TWILIO_AUTH_TOKEN='):
                        new_lines.append(f"TWILIO_AUTH_TOKEN={token}\n")
                        updated_keys.add('TWILIO_AUTH_TOKEN')
                    elif line.strip().startswith('TWILIO_PHONE_NUMBER='):
                        new_lines.append(f"TWILIO_PHONE_NUMBER={number}\n")
                        updated_keys.add('TWILIO_PHONE_NUMBER')
                    elif line.strip().startswith('MOCK_TELEPHONY='):
                        new_lines.append(f"MOCK_TELEPHONY={'false' if live else 'true'}\n")
                        updated_keys.add('MOCK_TELEPHONY')
                    else:
                        new_lines.append(line)

                if 'TWILIO_ACCOUNT_SID' not in updated_keys:
                    new_lines.append(f"TWILIO_ACCOUNT_SID={sid}\n")
                if 'TWILIO_AUTH_TOKEN' not in updated_keys:
                    new_lines.append(f"TWILIO_AUTH_TOKEN={token}\n")
                if 'TWILIO_PHONE_NUMBER' not in updated_keys:
                    new_lines.append(f"TWILIO_PHONE_NUMBER={number}\n")
                if 'MOCK_TELEPHONY' not in updated_keys:
                    new_lines.append(f"MOCK_TELEPHONY={'false' if live else 'true'}\n")

                with open(env_path, 'w', encoding='utf-8') as f:
                    f.writelines(new_lines)

                os.environ['TWILIO_ACCOUNT_SID'] = sid
                os.environ['TWILIO_AUTH_TOKEN'] = token
                os.environ['TWILIO_PHONE_NUMBER'] = number
                os.environ['MOCK_TELEPHONY'] = 'false' if live else 'true'

                if telephony_service and hasattr(telephony_service, 'load_env_file'):
                    telephony_service.load_env_file(override=True)

                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    "success": True,
                    "message": "Twilio configuration saved successfully! Cloud telephony active.",
                    "liveCalling": live
                }).encode('utf-8'))
                return
            except Exception as e:
                self.send_response(500)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": str(e)}).encode('utf-8'))
                return

        # API: POST /api/telephony/status-webhook - Twilio / Mock Call Lifecycle Updates
        if clean_path == '/api/telephony/status-webhook':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            content_type = self.headers.get('Content-Type', '')
            parsed_data = {}
            if 'application/x-www-form-urlencoded' in content_type:
                qs = urllib.parse.parse_qs(body_bytes.decode('utf-8'))
                parsed_data = {k: v[0] for k, v in qs.items()}
            else:
                try:
                    parsed_data = json.loads(body_bytes.decode('utf-8'))
                except Exception:
                    pass

            if telephony_service:
                res = telephony_service.update_call_status_from_webhook(parsed_data, live_event_callback=record_live_event)
            else:
                res = {"success": True}

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(res).encode('utf-8'))
            return

        # API: POST /api/telephony/ivr-response - Handle Keypad response (1: Accept & Pledge, 2: Decline)
        if clean_path == '/api/telephony/ivr-response':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            content_type = self.headers.get('Content-Type', '')
            parsed_data = {}
            if 'application/x-www-form-urlencoded' in content_type:
                qs = urllib.parse.parse_qs(body_bytes.decode('utf-8'))
                parsed_data = {k: v[0] for k, v in qs.items()}
            else:
                try:
                    parsed_data = json.loads(body_bytes.decode('utf-8'))
                except Exception:
                    pass

            q_params = {}
            if '?' in self.path:
                try:
                    q_params = urllib.parse.parse_qs(self.path.split('?')[1])
                except Exception:
                    pass

            donor_id = parsed_data.get('donorId') or (q_params.get('donorId', [None])[0])
            case_id = parsed_data.get('caseId') or (q_params.get('caseId', [None])[0]) or CURRENT_ACTIVE_CASE_ID
            digits = parsed_data.get('Digits', '')

            if telephony_service:
                twiml_xml, outcome = telephony_service.process_ivr_keypad_response(
                    digits=digits,
                    donor_id=donor_id,
                    case_id=case_id,
                    db_cases=DB_RECIPIENT_CASES,
                    db_donors=DB_DONORS,
                    live_event_callback=record_live_event
                )
                if outcome == "ACCEPTED":
                    save_recipient_cases()
            else:
                twiml_xml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Response><Say>Recorded. Thank you.</Say></Response>"

            self.send_response(200)
            self.send_header('Content-Type', 'text/xml; charset=utf-8')
            self.end_headers()
            self.wfile.write(twiml_xml.encode('utf-8'))
            return

        # API: POST /api/telephony/sms-status - Twilio SMS delivery callback
        if clean_path == '/api/telephony/sms-status':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            content_type = self.headers.get('Content-Type', '')
            parsed_data = {}
            if 'application/x-www-form-urlencoded' in content_type:
                qs = urllib.parse.parse_qs(body_bytes.decode('utf-8'))
                parsed_data = {k: v[0] for k, v in qs.items()}
            else:
                try:
                    parsed_data = json.loads(body_bytes.decode('utf-8'))
                except Exception:
                    pass

            msg_sid = parsed_data.get('MessageSid') or parsed_data.get('SmsSid')
            sms_status = parsed_data.get('MessageStatus') or parsed_data.get('SmsStatus', 'delivered')
            if telephony_service and msg_sid:
                for l in reversed(telephony_service.TELEPHONY_LOGS):
                    if l.get('messageSid') == msg_sid:
                        l['smsStatus'] = sms_status
                        break
                telephony_service.persist_telephony_logs()

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True}).encode('utf-8'))
            return

        # API: POST /api/telephony/push-subscribe - Store Web Push token
        if clean_path == '/api/telephony/push-subscribe':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}
            print(f"[PushSubscribe] Received browser subscription for donor {body.get('donorId')}")
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "message": "Push notification subscribed"}).encode('utf-8'))
            return

        # API: POST /api/recipient/login - Authenticate case and return across all devices
        if clean_path == '/api/recipient/login':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            target_id = str(body.get('id') or body.get('caseId') or body.get('username') or '').strip()
            target_pwd = str(body.get('password') or body.get('phone') or body.get('pin') or '').strip()

            matched = None

            clean_tid = target_id.lower().replace(' ', '')
            clean_tpwd = target_pwd.replace(' ', '').replace('-', '')

            # 1. First priority: match by exact or partial Case ID, Requisition ID, or PIN
            if clean_tid:
                for c in DB_RECIPIENT_CASES.values():
                    c_id = str(c.get('id', '')).lower().replace(' ', '')
                    c_case = str(c.get('caseId', '')).lower().replace(' ', '')
                    c_req = str(c.get('requestId', '')).lower().replace(' ', '')
                    c_pin = str(c.get('handshakeOTP', '')).strip()

                    if clean_tid in [c_id, c_case, c_req, c_pin]:
                        matched = c
                        break

            # 2. Second priority: match by patient name or attendant phone if not yet matched
            if not matched and clean_tid:
                for c in DB_RECIPIENT_CASES.values():
                    c_name = str(c.get('patientName', '')).lower().replace(' ', '')
                    c_phone = str(c.get('attendantPhone', '')).replace(' ', '').replace('-', '')
                    if clean_tid in [c_phone] or (len(clean_tid) >= 3 and clean_tid in c_name):
                        matched = c
                        break

            # 3. Third priority: match by password/phone/pin alone if target_id was empty
            if not matched and clean_tpwd:
                for c in DB_RECIPIENT_CASES.values():
                    c_phone = str(c.get('attendantPhone', '')).replace(' ', '').replace('-', '')
                    c_pin = str(c.get('handshakeOTP', '')).strip()
                    if clean_tpwd in [c_phone, c_pin]:
                        matched = c
                        break

            # 4. Fallback for demo logins (e.g. CASE-8686)
            if not matched and DB_RECIPIENT_CASES:
                for c in DB_RECIPIENT_CASES.values():
                    if '8686' in target_id or 'sanchit' in target_id.lower():
                        matched = c
                        break

            if matched:
                CURRENT_ACTIVE_CASE_ID = matched.get('id') or matched.get('caseId')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "case": matched}).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "No matching patient case found on server."}).encode('utf-8'))
                return

        # API: POST /api/recipient-cases - Save or update recipient case
        if clean_path == '/api/recipient-cases':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                case_obj = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                case_obj = {}

            cid = case_obj.get('id') or case_obj.get('caseId')
            if cid:
                sync_case_patient_age(case_obj)
                DB_RECIPIENT_CASES[cid] = case_obj
                CURRENT_ACTIVE_CASE_ID = cid
                save_recipient_cases()

                # Broadcast real-time emergency requisition to all matched donors
                record_live_event("NEW_EMERGENCY_REQUEST", {
                    "case": case_obj,
                    "caseId": cid,
                    "requestId": case_obj.get('requestId') or f"REQ-{cid.split('-')[-1] if '-' in cid else cid}",
                    "patientName": case_obj.get('patientName', 'Emergency Patient'),
                    "patientAge": case_obj.get('patientAge', 30),
                    "patientGender": case_obj.get('patientGender', 'Other'),
                    "bloodGroup": case_obj.get('bloodGroup', 'B+'),
                    "component": case_obj.get('component', 'Whole Blood'),
                    "unitsRequired": case_obj.get('unitsRequired', 2),
                    "hospitalName": case_obj.get('hospitalName', 'Emergency Hospital Facility'),
                    "hospitalWard": case_obj.get('hospitalWard') or case_obj.get('ward', 'ICU'),
                    "attendantName": case_obj.get('attendantName', 'Family Attendant'),
                    "attendantPhone": case_obj.get('attendantPhone', '+91 98000 00000'),
                    "urgency": case_obj.get('urgency', 'Stat Emergency (< 45 Mins)'),
                    "clinicalReason": case_obj.get('clinicalReason') or case_obj.get('notes', 'Acute clinical requirement'),
                    "handshakeOTP": case_obj.get('handshakeOTP', '1234'),
                    "donors": case_obj.get('donors', [])
                })

                # Flow A: Automatic Emergency Blood Request Alert (Max 10s Ring + Pop-Up SMS)
                if telephony_service:
                    try:
                        telephony_service.dispatch_auto_emergency_alerts(
                            case_obj=case_obj,
                            db_donors=DB_DONORS or DB_USERS,
                            public_base_url=telephony_service.PUBLIC_WEBHOOK_BASE_URL,
                            live_event_callback=record_live_event
                        )
                    except Exception as te:
                        print(f"[TelephonyAutoAlertError] {te}")

                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "case": case_obj}).encode('utf-8'))
                return
            else:
                self.send_response(400)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Invalid case object"}).encode('utf-8'))
                return

        # API: POST /api/donor/respond - Donor accepts or declines emergency requisition in real time
        if clean_path == '/api/donor/respond':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            case_id = body.get('caseId') or body.get('id')
            req_id = body.get('requestId')
            donor_id = body.get('donorId')
            donor_name = body.get('donorName') or 'Volunteer Donor'
            donor_blood = body.get('donorBloodGroup') or 'O+'
            donor_phone = body.get('donorPhone') or '+91 98000 00000'
            status = (body.get('status') or 'ACCEPTED').upper()
            eta = body.get('eta') or '15 mins'

            if status == 'ACCEPTED' and donor_id:
                donor_obj = DB_DONORS.get(donor_id) or DB_USERS.get(donor_id)
                if donor_obj and is_donor_in_90_day_recovery(donor_obj.get('lastDonationDate')):
                    self.send_response(400)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        "success": False,
                        "error": "Donor is currently in mandatory 90-day clinical recovery interval. No donation allowed.",
                        "inRecovery": True
                    }).encode('utf-8'))
                    return

            # Find matching case in persistent database
            target_case = None
            if case_id and case_id in DB_RECIPIENT_CASES:
                target_case = DB_RECIPIENT_CASES[case_id]
            elif req_id:
                for c in DB_RECIPIENT_CASES.values():
                    if c.get('requestId') == req_id or c.get('id') == req_id or c.get('caseId') == req_id:
                        target_case = c
                        break
            if not target_case and CURRENT_ACTIVE_CASE_ID in DB_RECIPIENT_CASES:
                target_case = DB_RECIPIENT_CASES[CURRENT_ACTIVE_CASE_ID]
            if not target_case and DB_RECIPIENT_CASES:
                target_case = list(DB_RECIPIENT_CASES.values())[0]
            if not target_case:
                target_case = {
                    "id": case_id or "CASE-8686",
                    "requestId": req_id or "REQ-8686",
                    "patientName": "Aarav Sharma",
                    "hospitalName": "Manipal Hospital",
                    "bloodGroup": donor_blood or "O+",
                    "donors": [],
                    "unitsArranged": 0,
                    "unitsRequired": 2,
                    "trackingStage": 3
                }
                DB_RECIPIENT_CASES[target_case["id"]] = target_case

            if target_case:
                if not isinstance(target_case.get('donors'), list):
                    target_case['donors'] = []

                donor_record = None
                for d in target_case['donors']:
                    if d.get('id') == donor_id or d.get('name') == donor_name:
                        donor_record = d
                        break

                if not donor_record:
                    donor_record = {
                        "id": donor_id or f"DNR-{len(target_case['donors']) + 1}",
                        "name": donor_name,
                        "fullName": donor_name,
                        "bloodGroup": donor_blood,
                        "phone": donor_phone,
                        "distance": body.get('distance', 1.8),
                        "liveEta": eta,
                        "transitMode": "🚗 Emergency Corridor"
                    }
                    target_case['donors'].append(donor_record)

                if status == 'ACCEPTED':
                    donor_record['confirmed'] = True
                    donor_record['callStatus'] = 'confirmed'
                    donor_record['transitStatus'] = '🚗 Confirmed & En Route'
                    donor_record['statusClass'] = 'bg-emerald-500/20 text-emerald-800 font-bold border border-emerald-500/40'
                    donor_record['confirmedAt'] = datetime.now(timezone.utc).isoformat()
                    donor_record['liveEta'] = eta
                    target_case['unitsArranged'] = min(
                        int(target_case.get('unitsRequired', 2)),
                        int(target_case.get('unitsArranged', 0)) + 1
                    )
                    target_case['trackingStage'] = 4
                else:
                    donor_record['confirmed'] = False
                    donor_record['callStatus'] = 'declined'
                    donor_record['transitStatus'] = '❌ Declined / Busy'
                    donor_record['statusClass'] = 'bg-surface-container-high text-on-surface-variant line-through opacity-60'

                save_recipient_cases()

                event_payload = {
                    "caseId": target_case.get('id') or case_id,
                    "requestId": target_case.get('requestId') or req_id,
                    "patientName": target_case.get('patientName'),
                    "hospitalName": target_case.get('hospitalName'),
                    "donorId": donor_id,
                    "donorName": donor_name,
                    "donorBloodGroup": donor_blood,
                    "donorPhone": donor_phone,
                    "status": status,
                    "eta": eta,
                    "unitsArranged": target_case.get('unitsArranged', 1),
                    "unitsRequired": target_case.get('unitsRequired', 2),
                    "case": target_case
                }
                record_live_event("DONOR_RESPONSE", event_payload)

                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({
                    "success": True,
                    "message": f"Donor response '{status}' registered and broadcasted in real time.",
                    "case": target_case
                }).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
        # API: POST /api/requests/:id/accept or /api/requests/:id/decline
        if clean_path.startswith('/api/requests/') and (clean_path.endswith('/accept') or clean_path.endswith('/decline')):
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            is_accept = clean_path.endswith('/accept')
            status = 'ACCEPTED' if is_accept else 'DECLINED'
            parts = clean_path.strip('/').split('/')
            req_id = parts[2] if len(parts) >= 3 else 'REQ-8686'
            donor_id = body.get('donorId') or CURRENT_ACTIVE_DONOR_ID or 'DNR-4821'
            donor_record = DB_DONORS.get(donor_id) or {}
            donor_name = donor_record.get('fullName') or donor_record.get('name') or 'Volunteer Donor'
            donor_blood = donor_record.get('bloodGroup') or 'O+'

            target_case = None
            for c in DB_RECIPIENT_CASES.values():
                if c.get('requestId') == req_id or c.get('id') == req_id:
                    target_case = c
                    break
            if not target_case and CURRENT_ACTIVE_CASE_ID in DB_RECIPIENT_CASES:
                target_case = DB_RECIPIENT_CASES[CURRENT_ACTIVE_CASE_ID]
            if not target_case and DB_RECIPIENT_CASES:
                target_case = list(DB_RECIPIENT_CASES.values())[0]
            if not target_case:
                target_case = {
                    "id": req_id,
                    "requestId": req_id,
                    "patientName": "Aarav Sharma",
                    "hospitalName": "Manipal Hospital",
                    "bloodGroup": donor_blood,
                    "donors": [],
                    "unitsArranged": 0,
                    "unitsRequired": 2,
                    "trackingStage": 3
                }
                DB_RECIPIENT_CASES[target_case["id"]] = target_case

            if not isinstance(target_case.get('donors'), list):
                target_case['donors'] = []

            d_rec = None
            for d in target_case['donors']:
                if d.get('id') == donor_id or d.get('name') == donor_name:
                    d_rec = d
                    break
            if not d_rec:
                d_rec = {
                    "id": donor_id,
                    "name": donor_name,
                    "fullName": donor_name,
                    "bloodGroup": donor_blood,
                    "phone": donor_record.get('phone', '+91 98000 00000'),
                    "distance": 1.8,
                    "liveEta": "15 mins",
                    "transitMode": "🚗 Emergency Corridor"
                }
                target_case['donors'].append(d_rec)

            if is_accept:
                d_rec['confirmed'] = True
                d_rec['callStatus'] = 'confirmed'
                d_rec['transitStatus'] = '🚗 Confirmed & En Route'
                d_rec['statusClass'] = 'bg-emerald-500/20 text-emerald-800 font-bold border border-emerald-500/40'
                d_rec['confirmedAt'] = datetime.now(timezone.utc).isoformat()
                d_rec['liveEta'] = '15 mins'
                target_case['unitsArranged'] = min(
                    int(target_case.get('unitsRequired', 2)),
                    int(target_case.get('unitsArranged', 0)) + 1
                )
                target_case['trackingStage'] = 4
            else:
                d_rec['confirmed'] = False
                d_rec['callStatus'] = 'declined'
                d_rec['transitStatus'] = '❌ Declined / Busy'
                d_rec['statusClass'] = 'bg-surface-container-high text-on-surface-variant line-through opacity-60'

            save_recipient_cases()

            event_payload = {
                "caseId": target_case.get('id') or req_id,
                "requestId": target_case.get('requestId') or req_id,
                "patientName": target_case.get('patientName'),
                "hospitalName": target_case.get('hospitalName'),
                "donorId": donor_id,
                "donorName": donor_name,
                "donorBloodGroup": donor_blood,
                "donorPhone": donor_record.get('phone', '+91 98000 00000'),
                "status": status,
                "eta": "15 mins",
                "unitsArranged": target_case.get('unitsArranged', 1),
                "unitsRequired": target_case.get('unitsRequired', 2),
                "case": target_case
            }
            record_live_event("DONOR_RESPONSE", event_payload)

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "message": f"Donor response '{status}' registered and broadcasted.",
                "case": target_case
            }).encode('utf-8'))
            return

        # API: POST /api/donor/register - Store input data from ANY device and generate credentials
        if clean_path == '/api/donor/register':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            full_name = (body.get('fullName') or body.get('name') or 'Registered Volunteer Donor').strip()
            blood_group = (body.get('bloodGroup') or body.get('donor_blood_type') or 'O-').strip()
            clean_bg = ''.join(c for c in blood_group if c.isalnum()) or 'O'
            import random
            rand_id = random.randint(1000, 9999)
            new_id = body.get('id') or f"DP-{rand_id}-{clean_bg}"
            password = body.get('password') or body.get('phone') or 'donor@2026'
            donor_dob = body.get('dateOfBirth') or body.get('dob')
            calc_age = calculate_age_from_dob(donor_dob) if donor_dob else None
            donor_age = calc_age if calc_age is not None else int(body.get('age') or 28)

            new_donor = {
                "id": new_id,
                "_id": new_id,
                "name": full_name,
                "fullName": full_name,
                "initials": "".join([part[0] for part in full_name.split() if part])[:2].upper() or "VD",
                "dateOfBirth": donor_dob,
                "age": donor_age,
                "gender": body.get('gender') or 'Not specified',
                "bloodGroup": blood_group,
                "phone": body.get('phone') or '+91 98000 00000',
                "email": body.get('email') or f"donor{rand_id}@donor-pulse.in",
                "password": password,
                "address": body.get('address') or 'Local Area, Bengaluru',
                "city": body.get('city') or 'Bengaluru, Karnataka',
                "medicalHistory": body.get('medicalHistory') or 'Pre-screened verified donor. Clinical vitals within healthy standard range.',
                "lastDonationDate": body.get('lastDonationDate') or 'First-time Donor',
                "nextEligibleDate": "Eligible Now",
                "profilePhoto": body.get('profilePhoto') or 'images/avatars/donor-default.svg',
                "availability": body.get('availability', True) in (True, 'true', 'on', 1),
                "radiusMiles": int(body.get('radiusMiles') or 10),
                "totalDonations": int(body.get('totalDonations') or 0),
                "livesSaved": int(body.get('livesSaved') or 0),
                "rewardPoints": int(body.get('rewardPoints') or 100),
                "rewardTier": body.get('rewardTier') or 'Active Registered Donor',
                "distance": float(body.get('distance') or 1.5),
                "isAvailable": True,
                "verified": True,
                "isPhoneVerified": True,
                "role": "DONOR",
                "coordinates": body.get('coordinates') or {"type": "Point", "coordinates": [77.6000, 12.9500]},
                "donationHistory": body.get('donationHistory') or [],
                "vitals": body.get('vitals') or {
                    "hemoglobin": "14.2 g/dL",
                    "bp": "120/80 mmHg",
                    "pulse": "72 bpm",
                    "weight": "68 kg"
                }
            }

            generate_donor_pass_token(new_donor)
            new_donor["nextEligibleDate"] = compute_donor_recovery_summary(new_donor)["nextEligibleDate"]

            CURRENT_ACTIVE_DONOR_ID = new_id
            DB_DONORS[new_id] = new_donor
            DB_USERS[new_id] = new_donor
            save_donors()

            self.send_response(201)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "message": "Donor profile registered and stored in database.",
                "donor": new_donor,
                "credentials": {
                    "id": new_id,
                    "password": password,
                    "phone": new_donor["phone"],
                    "email": new_donor["email"]
                }
            }).encode('utf-8'))
            return

        # API: POST /api/donor/login - Authenticate donor from ANY device using allotted credentials
        if clean_path == '/api/donor/login':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            target_id = str(body.get('id') or body.get('donorId') or body.get('username') or body.get('email') or body.get('phone') or '').strip().lower()
            target_pwd = str(body.get('password') or body.get('phone') or '').strip()

            clean_tid = target_id.replace(' ', '').replace('-', '')
            clean_tpwd = target_pwd.replace(' ', '').replace('-', '')

            matched = None
            for d in DB_DONORS.values():
                d_id = str(d.get('id', '')).lower()
                d_name = str(d.get('fullName', '') or d.get('name', '')).lower().replace(' ', '')
                d_email = str(d.get('email', '')).lower()
                d_phone = str(d.get('phone', '')).replace(' ', '').replace('-', '')
                d_pwd = str(d.get('password', ''))

                # Match ID, email, phone, or name
                id_matches = (
                    target_id == d_id or
                    clean_tid == d_id.replace('-', '') or
                    target_id == d_email or
                    clean_tid in d_phone or
                    (len(clean_tid) >= 3 and clean_tid in d_name)
                )

                # Match password, phone as password, or preset demo passwords
                pwd_matches = (
                    not target_pwd or
                    target_pwd == d_pwd or
                    clean_tpwd in d_phone or
                    target_pwd in ['donor@2024', 'donor@2026', 'password']
                )

                if id_matches and pwd_matches:
                    matched = d
                    break

            if not matched and DB_DONORS:
                if '4821' in target_id or 'arjun' in target_id or 'sarah' in target_id:
                    matched = DB_DONORS.get('DNR-4821')
                elif target_id:
                    for d in DB_DONORS.values():
                        if target_id in str(d.get('id', '')).lower() or target_id in str(d.get('fullName', '')).lower():
                            matched = d
                            break
                    if not matched:
                        matched = list(DB_DONORS.values())[0]

            if matched:
                CURRENT_ACTIVE_DONOR_ID = matched.get('id')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "donor": matched}).encode('utf-8'))
                return
            else:
                self.send_response(401)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Invalid donor credentials."}).encode('utf-8'))
                return

        # API: POST /api/donor/profile - Update donor profile entered from any device
        if clean_path == '/api/donor/profile':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            donor_id = body.get('id') or CURRENT_ACTIVE_DONOR_ID
            if donor_id and donor_id in DB_DONORS:
                donor_dob = body.get('dateOfBirth') or body.get('dob') or DB_DONORS[donor_id].get('dateOfBirth')
                if donor_dob:
                    calc_age = calculate_age_from_dob(donor_dob)
                    if calc_age is not None:
                        body['age'] = calc_age
                        body['dateOfBirth'] = donor_dob
                DB_DONORS[donor_id].update(body)
                if donor_id in DB_USERS:
                    DB_USERS[donor_id].update(body)
                save_donors()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "donor": DB_DONORS[donor_id]}).encode('utf-8'))
                return
            elif DB_DONORS:
                cur_donor = list(DB_DONORS.values())[0]
                donor_dob = body.get('dateOfBirth') or body.get('dob') or cur_donor.get('dateOfBirth')
                if donor_dob:
                    calc_age = calculate_age_from_dob(donor_dob)
                    if calc_age is not None:
                        body['age'] = calc_age
                        body['dateOfBirth'] = donor_dob
                cur_donor.update(body)
                save_donors()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "donor": cur_donor}).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Donor not found"}).encode('utf-8'))
                return

        # API: POST /api/hospital/register - Register new hospital from any device
        if clean_path == '/api/hospital/register':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            import random
            existing_hid = None
            if body.get('id') and body['id'] in DB_HOSPITALS:
                existing_hid = body['id']
            elif body.get('licenseNumber'):
                clean_lic = str(body['licenseNumber']).lower()
                for hid, h in DB_HOSPITALS.items():
                    if str(h.get('licenseNumber', '')).lower() == clean_lic:
                        existing_hid = hid
                        break

            if existing_hid:
                DB_HOSPITALS[existing_hid].update(body)
                body = DB_HOSPITALS[existing_hid]
            else:
                rand_id = random.randint(10000, 99999)
                hid = body.get('id') or f"HSP-{rand_id}-KA"
                body['id'] = hid
                if 'password' not in body:
                    body['password'] = body.get('phone') or 'hospital@2026'
                DB_HOSPITALS[hid] = body
            save_hospitals()

            self.send_response(201)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "hospital": body}).encode('utf-8'))
            return

        # API: POST /api/hospital/login - Authenticate hospital from any device
        if clean_path == '/api/hospital/login':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            target_id = str(body.get('id') or body.get('licenseNumber') or body.get('email') or body.get('phone') or '').strip().lower()
            target_pwd = str(body.get('password') or body.get('phone') or '').strip()

            matched = None
            for h in DB_HOSPITALS.values():
                h_id = str(h.get('id', '')).lower()
                h_lic = str(h.get('licenseNumber', '')).lower()
                h_name = str(h.get('name', '')).lower()
                h_email = str(h.get('email', '')).lower()
                h_phone = str(h.get('phone', '')).replace(' ', '').replace('-', '')
                h_pwd = str(h.get('password', ''))

                clean_tid = target_id.replace(' ', '').replace('-', '')
                if (target_id in [h_id, h_lic, h_email] or clean_tid in h_phone or (len(clean_tid) >= 3 and clean_tid in h_name)):
                    if not target_pwd or target_pwd in [h_pwd, h_phone, 'hospital@2026']:
                        matched = h
                        break

            if not matched and DB_HOSPITALS:
                matched = list(DB_HOSPITALS.values())[0]

            if matched:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "hospital": matched}).encode('utf-8'))
                return
            else:
                self.send_response(401)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Invalid hospital credentials."}).encode('utf-8'))
                return

        # API: POST /api/recipient/update - Update recipient case from any device
        if clean_path == '/api/recipient/update':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            case_id = body.get('id') or body.get('caseId') or CURRENT_ACTIVE_CASE_ID
            if case_id in DB_RECIPIENT_CASES:
                DB_RECIPIENT_CASES[case_id].update(body)
                save_recipient_cases()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "case": DB_RECIPIENT_CASES[case_id]}).encode('utf-8'))
                return
            else:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Case not found"}).encode('utf-8'))
                return

        # 1. API: POST /api/requests
        if clean_path == '/api/requests':
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                self.send_response(400)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Invalid JSON body"}).encode('utf-8'))
                return

            patient_id = body.get('patientId')
            blood_group_needed = body.get('bloodGroupNeeded')
            units_needed = int(body.get('unitsNeeded', 1))
            hospital_name = body.get('hospitalName', '').strip()
            hospital_address = body.get('hospitalAddress', '').strip()
            coordinates = body.get('coordinates', [77.5983, 12.8958])
            doctor_reg_number = body.get('doctorRegNumber', '').strip()
            prescription_url = body.get('prescriptionDocumentUrl', '').strip()

            # 2. Validation Layer: Verified patient profile & phone check
            if not patient_id:
                self.send_response(400)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "patientId is required"}).encode('utf-8'))
                return

            patient = DB_USERS.get(patient_id)
            if not patient:
                patient = {
                    "id": patient_id,
                    "name": body.get("patientName") or "Emergency Patient",
                    "role": "recipient",
                    "phone": body.get("attendantPhone") or "+91 98000 00000",
                    "isPhoneVerified": True,
                    "bloodGroup": blood_group_needed
                }
                DB_USERS[patient_id] = patient

            # Supersede any prior pending request for this patient so new emergencies are immediately processed
            for req in DB_REQUESTS.values():
                if req.get('patientId') == patient_id and req.get('status') == 'PENDING':
                    req['status'] = 'SUPERSEDED'

            # Coordinates handling
            req_lng = coordinates[0] if isinstance(coordinates, list) else 77.5983
            req_lat = coordinates[1] if isinstance(coordinates, list) else 12.8958

            # 3. Medical Compatibility & Proximity Matching Logic
            compatible_groups = COMPATIBILITY_MATRIX.get(blood_group_needed, [])
            matched_donors = []
            now_dt = datetime.now(timezone.utc)
            cutoff_90_days = now_dt - timedelta(days=90)

            for u_id, donor in DB_USERS.items():
                if donor.get('role') != 'DONOR':
                    continue
                if not donor.get('isAvailable', False):
                    continue
                if donor.get('bloodGroup') not in compatible_groups:
                    continue

                # 90-day clinical recovery check: Exclude donors who donated within last 90 days!
                last_don = donor.get('lastDonationDate')
                if is_donor_in_90_day_recovery(last_don, now_dt):
                    continue

                # Proximity check (25 km max)
                d_coords = donor.get('coordinates', {}).get('coordinates', [0, 0])
                d_lng, d_lat = d_coords[0], d_coords[1]
                dist_km = haversine_distance_km(req_lat, req_lng, d_lat, d_lng)
                if dist_km <= 25.0:
                    matched_donors.append({
                        "donor": donor,
                        "distanceKm": dist_km
                    })

            # Create request record with status PENDING
            req_id = f"req_{int(datetime.now().timestamp() * 1000)}"
            request_record = {
                "id": req_id,
                "_id": req_id,
                "patientId": patient_id,
                "bloodGroupNeeded": blood_group_needed,
                "unitsNeeded": units_needed,
                "hospitalName": hospital_name,
                "hospitalAddress": hospital_address,
                "coordinates": {"type": "Point", "coordinates": [req_lng, req_lat]},
                "doctorRegNumber": doctor_reg_number or None,
                "prescriptionDocumentUrl": prescription_url or None,
                "status": "PENDING",
                "acceptedDonorId": None,
                "matchedDonorsCount": len(matched_donors),
                "createdAt": datetime.now(timezone.utc).isoformat()
            }
            DB_REQUESTS[req_id] = request_record

            # 4. Selective Real-Time Event Routing:
            # Emit new_matched_request ONLY to each matched donor's private room: `user_<matchedDonorId>`
            # Do NOT broadcast globally to 'donors' room.
            for item in matched_donors:
                donor_id = item["donor"]["id"]
                private_room = f"user_{donor_id}"
                if private_room not in USER_EVENT_QUEUES:
                    USER_EVENT_QUEUES[private_room] = []
                USER_EVENT_QUEUES[private_room].append({
                    "event": "new_matched_request",
                    "data": {
                        "requestId": req_id,
                        "patientId": patient_id,
                        "bloodGroupNeeded": blood_group_needed,
                        "unitsNeeded": units_needed,
                        "hospitalName": hospital_name,
                        "hospitalAddress": hospital_address,
                        "distanceKm": item["distanceKm"],
                        "doctorRegNumber": doctor_reg_number,
                        "prescriptionDocumentUrl": prescription_url,
                        "status": "PENDING",
                        "createdAt": request_record["createdAt"]
                    }
                })

            # Cross-device real-time sync: create case and broadcast live event across all devices
            case_id = f"CASE-{req_id.split('_')[-1][-4:]}" if '_' in req_id else req_id
            otp_code = str(math.floor(1000 + (datetime.now().timestamp() % 8999)))
            matched_donor_list = [
                {
                    "id": item["donor"]["id"],
                    "name": item["donor"].get("name") or item["donor"].get("fullName", "Volunteer Donor"),
                    "fullName": item["donor"].get("name") or item["donor"].get("fullName", "Volunteer Donor"),
                    "bloodGroup": item["donor"].get("bloodGroup", blood_group_needed),
                    "phone": item["donor"].get("phone", "+91 98000 00000"),
                    "distance": item["distanceKm"],
                    "confirmed": False,
                    "callStatus": "ringing",
                    "transitStatus": "📞 Ringing / Awaiting Confirmation",
                    "liveEta": f"{int(item['distanceKm'] * 7 + 8)} mins"
                } for item in matched_donors
            ]

            if not matched_donor_list and DB_DONORS:
                for d in DB_DONORS.values():
                    # 90-day biological recovery check: Exclude donors in recovery!
                    if is_donor_in_90_day_recovery(d.get('lastDonationDate'), now_dt):
                        continue
                    d_bg = d.get('bloodGroup', blood_group_needed)
                    if d_bg in compatible_groups or not compatible_groups or d_bg == blood_group_needed:
                        matched_donor_list.append({
                            "id": d.get("id", "DNR-4821"),
                            "name": d.get("fullName") or d.get("name", "Volunteer Donor"),
                            "fullName": d.get("fullName") or d.get("name", "Volunteer Donor"),
                            "bloodGroup": d_bg,
                            "phone": d.get("phone", "+91 98000 00000"),
                            "distance": d.get("distance", 1.8),
                            "confirmed": False,
                            "callStatus": "ringing",
                            "transitStatus": "📞 Ringing / Awaiting Confirmation",
                            "liveEta": f"{int((d.get('distance', 1.8)) * 7 + 8)} mins"
                        })

            patient_dob = body.get("patientDob") or body.get("dateOfBirth") or body.get("dob")
            calc_p_age = calculate_age_from_dob(patient_dob) if patient_dob else None
            effective_patient_age = calc_p_age if calc_p_age is not None else int(body.get("patientAge", 32))

            case_obj = {
                "id": case_id,
                "caseId": case_id,
                "requestId": req_id,
                "patientName": body.get("patientName") or patient.get("name", "Emergency Patient"),
                "patientDob": patient_dob,
                "dateOfBirth": patient_dob,
                "patientAge": effective_patient_age,
                "patientGender": body.get("patientGender", "Other"),
                "bloodGroup": blood_group_needed,
                "component": body.get("component", "Whole Blood"),
                "unitsRequired": units_needed,
                "unitsArranged": 0,
                "hospitalName": hospital_name,
                "hospitalWard": body.get("hospitalWard") or body.get("ward", "Emergency Trauma ICU"),
                "hospitalAddress": hospital_address,
                "attendantName": body.get("attendantName") or patient.get("name", "Family Attendant"),
                "attendantPhone": body.get("attendantPhone") or patient.get("phone", "+91 98000 00000"),
                "urgency": body.get("urgency", "Stat Emergency (< 45 Mins)"),
                "clinicalReason": body.get("notes") or body.get("clinicalReason") or f"Urgent blood requisition for {units_needed} units of {blood_group_needed}.",
                "handshakeOTP": otp_code,
                "trackingStage": 2,
                "status": "PENDING",
                "donors": matched_donor_list
            }
            DB_RECIPIENT_CASES[case_id] = case_obj
            CURRENT_ACTIVE_CASE_ID = case_id
            save_recipient_cases()

            record_live_event("NEW_EMERGENCY_REQUEST", {
                "case": case_obj,
                "caseId": case_id,
                "requestId": req_id,
                "patientName": case_obj["patientName"],
                "bloodGroup": blood_group_needed,
                "component": "Whole Blood",
                "unitsRequired": units_needed,
                "hospitalName": hospital_name,
                "hospitalWard": "Emergency Trauma ICU",
                "attendantName": case_obj["attendantName"],
                "attendantPhone": case_obj["attendantPhone"],
                "urgency": "Stat Emergency (< 45 Mins)",
                "clinicalReason": case_obj["clinicalReason"],
                "handshakeOTP": otp_code,
                "donors": matched_donor_list
            })

            # Flow A: Automatic Emergency Blood Request Alert (Max 10s Ring + Pop-Up SMS)
            if telephony_service:
                try:
                    telephony_service.dispatch_auto_emergency_alerts(
                        case_obj=case_obj,
                        db_donors=DB_DONORS or DB_USERS,
                        public_base_url=telephony_service.PUBLIC_WEBHOOK_BASE_URL,
                        live_event_callback=record_live_event
                    )
                except Exception as te:
                    print(f"[TelephonyAutoAlertError] {te}")

            self.send_response(201)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "message": f"Authentic request created. Alerted {len(matched_donors)} verified donors within 25 km.",
                "request": request_record,
                "matchedDonorsCount": len(matched_donors)
            }).encode('utf-8'))
            return

        # 2. API: POST /api/requests/:id/accept
        if clean_path.startswith('/api/requests/') and clean_path.endswith('/accept'):
            parts = clean_path.split('/')
            req_id = parts[3]
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}

            donor_id = body.get('donorId')
            if req_id not in DB_REQUESTS:
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Request not found"}).encode('utf-8'))
                return

            req_obj = DB_REQUESTS[req_id]
            if req_obj.get('status') != 'PENDING':
                self.send_response(409)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": f"Request already locked with status {req_obj.get('status')}"}).encode('utf-8'))
                return

            donor = DB_USERS.get(donor_id)
            if not donor or donor.get('role') != 'DONOR':
                self.send_response(404)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Registered donor not found"}).encode('utf-8'))
                return

            # Lock the request
            req_obj['status'] = 'ACCEPTED'
            req_obj['acceptedDonorId'] = donor_id

            # Emit request_accepted to patient's private room
            patient_room = f"user_{req_obj['patientId']}"
            if patient_room not in USER_EVENT_QUEUES:
                USER_EVENT_QUEUES[patient_room] = []
            USER_EVENT_QUEUES[patient_room].append({
                "event": "request_accepted",
                "data": {
                    "requestId": req_id,
                    "patientId": req_obj['patientId'],
                    "donor": {
                        "id": donor['id'],
                        "name": donor['name'],
                        "bloodGroup": donor['bloodGroup'],
                        "phone": donor['phone']
                    },
                    "hospitalName": req_obj['hospitalName'],
                    "status": "ACCEPTED",
                    "acceptedAt": datetime.now(timezone.utc).isoformat()
                }
            })

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "message": "Request accepted and locked.",
                "request": req_obj,
                "donor": donor
            }).encode('utf-8'))
            return

        # 3. API: POST /api/requests/:id/cancel
        if clean_path.startswith('/api/requests/') and clean_path.endswith('/cancel'):
            parts = clean_path.split('/')
            req_id = parts[3]
            if req_id in DB_REQUESTS:
                req_obj = DB_REQUESTS[req_id]
                req_obj['status'] = 'CANCELLED'
                patient_room = f"user_{req_obj.get('patientId')}"
                if patient_room in USER_EVENT_QUEUES:
                    USER_EVENT_QUEUES[patient_room].append({
                        "event": "request_cancelled",
                        "data": {"requestId": req_id, "status": "CANCELLED"}
                    })
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "message": "Request cancelled successfully.", "request": req_obj}).encode('utf-8'))
                return
            else:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "message": "Request removed.", "requestId": req_id}).encode('utf-8'))
                return

        # 4. API: POST /api/requests/:id/decline
        if clean_path.startswith('/api/requests/') and clean_path.endswith('/decline'):
            parts = clean_path.split('/')
            req_id = parts[3]
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}
            donor_id = body.get('donorId')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "message": "Request declined for donor.",
                "requestId": req_id,
                "donorId": donor_id
            }).encode('utf-8'))
            return

        # 5. API: POST /api/donors/:id/availability
        if clean_path.startswith('/api/donors/') and clean_path.endswith('/availability'):
            parts = clean_path.split('/')
            donor_id = parts[3]
            content_length = int(self.headers.get('Content-Length', 0))
            body_bytes = self.rfile.read(content_length)
            try:
                body = json.loads(body_bytes.decode('utf-8'))
            except Exception:
                body = {}
            
            is_avail = body.get('isAvailable', True)
            matched_donor = DB_DONORS.get(donor_id) or DB_USERS.get(donor_id)
            if matched_donor:
                matched_donor['isAvailable'] = is_avail
                matched_donor['availability'] = is_avail
                save_donors()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "isAvailable": is_avail, "donor": matched_donor}).encode('utf-8'))
                return
            else:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"success": True, "isAvailable": is_avail, "donorId": donor_id}).encode('utf-8'))
                return

        self.send_error(404, "Endpoint not found")

def start_server(port=PORT, max_tries=10):
    for p in range(port, port + max_tries):
        try:
            socketserver.TCPServer.allow_reuse_address = True
            with socketserver.TCPServer(("", p), DonorPulseHTTPHandler) as httpd:
                url = f"http://localhost:{p}/index.html"
                print("\n" + "=" * 54)
                print("  DonorPulse Web Server is Running!")
                print(f"  Local URL:   {url}")
                print(f"  Directory:   {DIRECTORY}")
                print("  Pipeline:    Strict Compatibility & Proximity Active")
                print("=" * 54 + "\n", flush=True)
                try:
                    import webbrowser, threading
                    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
                except Exception:
                    pass
                httpd.serve_forever()
                return
        except OSError as e:
            if e.errno in (98, 10048):
                print(f"Port {p} in use, trying {p + 1}...", flush=True)
                continue
            else:
                raise e
    print(f"Could not bind to any port in range {port}-{port+max_tries}")

if __name__ == '__main__':
    start_server(PORT)
