import json
import hashlib

with open("data/donors.json", "r", encoding="utf-8") as f:
    donors = json.load(f)

def make_token(donor):
    did = str(donor.get("id", "DONOR"))
    if did == "D-AS-01":
        return "DP-PASS-88391"
    h = hashlib.sha256((did + "|" + str(donor.get("bloodGroup", ""))).encode("utf-8")).hexdigest()[:6].upper()
    short_id = "".join(c for c in did if c.isalnum())[-4:].upper()
    return f"DP-PASS-{short_id}-{h}"

for d in donors:
    did = d.get("id")
    if not d.get("passToken"):
        d["passToken"] = make_token(d)

    if did == "DNR-4821":
        d["dateOfBirth"] = d.get("dateOfBirth") or "1997-04-12"
        d["profilePhoto"] = "images/avatars/donor-arjun.svg"
        d["totalDonations"] = 3
        d["donationHistory"] = [
            {
                "id": "DON-8841",
                "date": "14 Jun 2026",
                "type": "Whole Blood",
                "units": "1 Unit (Whole Blood)",
                "hospital": "Apollo Hospitals, Indiranagar",
                "verified": True,
                "impact": "Emergency ICU Patient Stabilized"
            },
            {
                "id": "DON-7712",
                "date": "10 Mar 2026",
                "type": "Packed RBCs",
                "units": "1 Unit (Packed RBCs)",
                "hospital": "Manipal Blood Center, Old Airport Rd",
                "verified": True,
                "impact": "Surgical Hemostasis Support"
            },
            {
                "id": "DON-6405",
                "date": "18 Nov 2025",
                "type": "Whole Blood",
                "units": "1 Unit (Whole Blood)",
                "hospital": "St. John's Medical College Blood Bank, Koramangala",
                "verified": True,
                "impact": "Trauma Resuscitation Support"
            }
        ]
    elif did == "D-KM-01":
        d["dateOfBirth"] = d.get("dateOfBirth") or "1998-08-22"
        d["profilePhoto"] = "images/avatars/donor-karan.svg"
        d["totalDonations"] = 2
        d["donationHistory"] = [
            {
                "id": "DON-8410",
                "date": "18 May 2026",
                "type": "Whole Blood",
                "units": "1 Unit (Whole Blood)",
                "hospital": "Manipal Comprehensive Blood Centre, Indiranagar",
                "verified": True,
                "impact": "Critical Obstetric Care"
            },
            {
                "id": "DON-7092",
                "date": "04 Jan 2026",
                "type": "Platelets (SDP)",
                "units": "1 Unit (Platelets SDP)",
                "hospital": "Metro Trauma Blood Centre, Bengaluru",
                "verified": True,
                "impact": "Acute Dengue Recovery Support"
            }
        ]
    elif did == "D-AS-01":
        d["dateOfBirth"] = d.get("dateOfBirth") or "2000-02-14"
        d["profilePhoto"] = "images/avatars/donor-ananya.svg"
        d["totalDonations"] = 6
        d["livesSaved"] = 18
        d["donationHistory"] = [
            {
                "id": "DON-8790",
                "date": "01 Jun 2026",
                "type": "Platelets (SDP)",
                "units": "1 Unit (Platelets SDP)",
                "hospital": "Apollo Hospitals & Apex Trauma Centre, Bannerghatta",
                "verified": True,
                "impact": "Onco-Haematology Transfusion"
            },
            {
                "id": "DON-7520",
                "date": "18 Feb 2026",
                "type": "Whole Blood",
                "units": "1 Unit (Whole Blood)",
                "hospital": "AIIMS Regional Blood Transfusion Centre",
                "verified": True,
                "impact": "Emergency Trauma Resuscitation"
            },
            {
                "id": "DON-6318",
                "date": "12 Oct 2025",
                "type": "Packed RBCs",
                "units": "1 Unit (Packed RBCs)",
                "hospital": "Fortis Memorial Blood Centre, Bengaluru",
                "verified": True,
                "impact": "Post-Operative Support"
            },
            {
                "id": "DON-5104",
                "date": "05 Jun 2025",
                "type": "Whole Blood",
                "units": "1 Unit (Whole Blood)",
                "hospital": "Manipal Blood Center, Old Airport Rd",
                "verified": True,
                "impact": "Pediatric ICU Emergency"
            },
            {
                "id": "DON-4289",
                "date": "20 Jan 2025",
                "type": "Whole Blood",
                "units": "1 Unit (Whole Blood)",
                "hospital": "Apollo Hospitals, Indiranagar",
                "verified": True,
                "impact": "Cardiac Surgery Standby"
            },
            {
                "id": "DON-3102",
                "date": "15 Aug 2024",
                "type": "Whole Blood",
                "units": "1 Unit (Whole Blood)",
                "hospital": "Metro Trauma Blood Centre",
                "verified": True,
                "impact": "National Blood Drive Attested"
            }
        ]
    elif "Priya" in (d.get("fullName") or ""):
        d["dateOfBirth"] = d.get("dateOfBirth") or "1999-03-15"
        d["profilePhoto"] = "images/avatars/donor-priya.svg"
    else:
        d["dateOfBirth"] = d.get("dateOfBirth") or "1998-06-10"
        d["profilePhoto"] = d.get("profilePhoto") or "images/avatars/donor-default.svg"

with open("data/donors.json", "w", encoding="utf-8") as f:
    json.dump(donors, f, indent=2)

print(f"Updated {len(donors)} donors cleanly.")
