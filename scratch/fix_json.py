import json

with open('data/recipient_cases.json', 'r', encoding='utf-8') as f:
    lines = f.readlines()

new_lines = []
skip = False
i = 0
while i < len(lines):
    if lines[i].startswith('<<<<<<<'):
        # Block 1
        if i == 48:
            new_lines.append('        "confirmedAt": "2026-11-04T13:41:23.718562+00:00"\n')
            new_lines.append('      },\n')
            new_lines.append('      {\n')
            new_lines.append('        "id": "DNR-4821",\n')
            new_lines.append('        "name": "Arjun Nair",\n')
            new_lines.append('        "fullName": "Arjun Nair",\n')
            new_lines.append('        "bloodGroup": "O-",\n')
            new_lines.append('        "phone": "+91 9258011799",\n')
            new_lines.append('        "distance": 1.5,\n')
            new_lines.append('        "liveEta": "15 mins",\n')
            new_lines.append('        "confirmed": true,\n')
            new_lines.append('        "pledgedVia": "IVR_KEYPAD_1",\n')
            new_lines.append('        "confirmedAt": "15:26:32"\n')
            # skip until >>>>>>> line
            while i < len(lines) and not lines[i].startswith('>>>>>>>'):
                i += 1
            i += 1 # skip >>>>>>>
            if i < len(lines) and lines[i].strip() == '}':
                i += 1 # skip duplicate }
            continue
        elif 'status": "Donor En Route"' in "".join(lines[i:i+10]):
            new_lines.append('    },\n')
            new_lines.append('    "patientDob": "1996-05-18",\n')
            new_lines.append('    "dateOfBirth": "1996-05-18",\n')
            new_lines.append('    "status": "Donor En Route"\n')
            while i < len(lines) and not lines[i].startswith('>>>>>>>'):
                i += 1
            i += 1
            continue
        elif 'patientDob": "1994-05-18"' in "".join(lines[i:i+10]):
            new_lines.append('    ],\n')
            new_lines.append('    "patientDob": "1994-05-18",\n')
            new_lines.append('    "dateOfBirth": "1994-05-18"\n')
            new_lines.append('  },\n')
            while i < len(lines) and not lines[i].startswith('>>>>>>>'):
                i += 1
            i += 1
            continue
    new_lines.append(lines[i])
    i += 1

result = "".join(new_lines)
parsed = json.loads(result)
with open('data/recipient_cases.json', 'w', encoding='utf-8') as f:
    f.write(result)

print(f"SUCCESS! Successfully validated JSON. {len(parsed)} cases loaded.")
