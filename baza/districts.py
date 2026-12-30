"""The 30 districts of Rwanda. A district is stored as its name in lower case."""

NAMES = [
    # City of Kigali
    "Gasabo",
    "Kicukiro",
    "Nyarugenge",
    # Northern Province
    "Burera",
    "Gakenke",
    "Gicumbi",
    "Musanze",
    "Rulindo",
    # Southern Province
    "Gisagara",
    "Huye",
    "Kamonyi",
    "Muhanga",
    "Nyamagabe",
    "Nyanza",
    "Nyaruguru",
    "Ruhango",
    # Eastern Province
    "Bugesera",
    "Gatsibo",
    "Kayonza",
    "Kirehe",
    "Ngoma",
    "Nyagatare",
    "Rwamagana",
    # Western Province
    "Karongi",
    "Ngororero",
    "Nyabihu",
    "Nyamasheke",
    "Rubavu",
    "Rusizi",
    "Rutsiro",
]

CHOICES = [(name.lower(), name) for name in NAMES]
CODES = frozenset(code for code, _ in CHOICES)
