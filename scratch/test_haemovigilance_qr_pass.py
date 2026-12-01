import json
import urllib.request

BASE = "http://localhost:3000"

def get_json(path):
    req = urllib.request.urlopen(BASE + path, timeout=5)
    assert req.getcode() == 200, f"Expected 200 for {path}, got {req.getcode()}"
    return json.loads(req.read().decode("utf-8"))

def get_html(path):
    req = urllib.request.urlopen(BASE + path, timeout=5)
    assert req.getcode() == 200, f"Expected 200 for {path}, got {req.getcode()}"
    return req.read().decode("utf-8")

# 1. Static files & standalone pass pop-up page
for path in [
    "/index.html",
    "/donor-pass.html?id=D-AS-01&token=DP-PASS-88391",
    "/js/qrcode-gen.js",
    "/js/app.js",
    "/js/router.js",
    "/images/avatars/donor-arjun.svg",
    "/images/avatars/donor-ananya.svg",
    "/images/avatars/donor-karan.svg",
    "/images/avatars/donor-priya.svg",
    "/images/avatars/donor-default.svg",
]:
    body = get_html(path)
    assert len(body) > 100, f"Empty body for {path}"
print("PASS: All HTML, JS, and SVG avatar assets served with 200 OK.")

# 2. Network info endpoint
net = get_json("/api/network-info")
assert net["success"] is True and net["port"] == 3000
print("PASS: /api/network-info ->", net)

# 3. Verify Donor Pass Dossier API for multiple donors
for did in ["DNR-4821", "D-AS-01", "D-KM-01", "DP-2759-B"]:
    res = get_json(f"/api/donor-pass/{did}")
    assert res["success"] is True and res["verified"] is True
    p = res["passDossier"]
    required_keys = [
        "fullName", "donorId", "passToken", "profilePhoto", "dateOfBirth",
        "phone", "bloodGroup", "lastDonationDate", "nextEligibleDate",
        "totalSuccessfulDonations", "last5Donations", "vitals", "medicalHistory"
    ]
    for k in required_keys:
        assert k in p, f"Missing {k} for {did}"
    assert p["donorId"] == did
    assert len(p["last5Donations"]) <= 5
    print(f"PASS: /api/donor-pass/{did} -> name={p['fullName']}, blood={p['bloodGroup']}, dob={p['dateOfBirth']}, phone={p['phone']}, last={p['lastDonationDate']}, next={p['nextEligibleDate']}, total={p['totalSuccessfulDonations']}, last5_count={len(p['last5Donations'])}, token={p['passToken']}")

# 4. Specifically verify D-AS-01 has total 6 donations and last5Donations capped at 5
ananya = get_json("/api/donor-pass/D-AS-01")["passDossier"]
assert ananya["totalSuccessfulDonations"] == 6, f"Expected 6, got {ananya['totalSuccessfulDonations']}"
assert len(ananya["last5Donations"]) == 5, f"Expected 5, got {len(ananya['last5Donations'])}"
print("PASS: D-AS-01 shows 6 total donations & slices history cleanly to last 5.")

# 5. Distinct tokens per donor
all_donors = get_json("/api/donors")["donors"]
tokens = [d.get("passToken") for d in all_donors]
assert all(tokens), "Every donor must have a passToken"
assert len(set(tokens)) == len(tokens), f"Tokens must be unique per donor, found duplicates: {tokens}"
print(f"PASS: All {len(all_donors)} donors have unique passToken values.")
