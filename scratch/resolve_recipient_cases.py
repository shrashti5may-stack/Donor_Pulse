import json

with open("data/recipient_cases.json", "r", encoding="utf-8") as f:
    lines = f.read().splitlines()

# 1. Block 1: lines[48:66] (i.e. line 49 through line 66)
# Target to replace:
# Line 49: <<<<<<< HEAD
# Line 50:         "confirmedAt": "2026-11-04T13:41:23.718562+00:00"
# Line 51: =======
# Line 52:         "confirmedAt": "2026-11-04T12:06:23.357603+00:00"
# Line 53:       },
# ...
# Line 64:         "confirmedAt": "15:26:32"
# Line 65: >>>>>>> 0a7e0e275d91743c04939b4a3f5de22ff67f8088
# Line 66:       }
new_block1 = [
    '        "confirmedAt": "2026-11-04T13:41:23.718562+00:00"',
    '      },',
    '      {',
    '        "id": "DNR-4821",',
    '        "name": "Arjun Nair",',
    '        "fullName": "Arjun Nair",',
    '        "bloodGroup": "O-",',
    '        "phone": "+91 9258011799",',
    '        "distance": 1.5,',
    '        "liveEta": "15 mins",',
    '        "confirmed": true,',
    '        "pledgedVia": "IVR_KEYPAD_1",',
    '        "confirmedAt": "15:26:32"',
    '      }'
]

# 2. Block 2: lines[80:88] (i.e. line 81 through line 88)
# Line 81: <<<<<<< HEAD
# Line 82:     }
# Line 83: =======
# Line 84:     },
# Line 85:     "patientDob": "1996-05-18",
# Line 86:     "dateOfBirth": "1996-05-18",
# Line 87:     "status": "Donor En Route"
# Line 88: >>>>>>> 0a7e0e275d91743c04939b4a3f5de22ff67f8088
new_block2 = [
    '    },',
    '    "patientDob": "1996-05-18",',
    '    "dateOfBirth": "1996-05-18",',
    '    "status": "Donor En Route"'
]

# Construct resolved lines step by step:
# Section A: 0 up to 48 (exclusive, so 0..47)
part1 = lines[0:48]
# Part 2: new_block1
# Section B: 66 up to 80 (exclusive, so 66..79)
part2 = lines[66:80]
# Part 3: new_block2
# Section C: 88 up to 1375 (exclusive, so 88..1374)
part3 = lines[88:1375]
# Conflict 3: lines[1375:1377] (lines 1376, 1377: <<<<<<< HEAD and =======) are omitted!
# Section D: 1377 up to 2134 (exclusive, so 1377..2133)
part4 = lines[1377:2134]
# Conflict 4: line[2134] (line 2135: >>>>>>>) is omitted!
# Section E: 2135 to end
part5 = lines[2135:]

resolved_lines = part1 + new_block1 + part2 + new_block2 + part3 + part4 + part5
resolved_text = "\n".join(resolved_lines)

try:
    data = json.loads(resolved_text)
    print(f"SUCCESS: Successfully parsed JSON! Total cases: {len(data)}")
    with open("data/recipient_cases.json", "w", encoding="utf-8") as f:
        f.write(resolved_text)
    print("Successfully wrote cleaned data/recipient_cases.json!")
except Exception as e:
    print(f"ERROR: Failed to parse JSON: {e}")
