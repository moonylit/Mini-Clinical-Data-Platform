"""Domain rules kept as plain data, so a reviewer can check them without reading SQL."""
import re

# Different spellings of the same unit (compared in lower case).
UNIT_ALIASES = {
    "[iu]/l": "U/L", "iu/l": "U/L", "k/ul": "10*3/uL", "percent": "%",
    "null": None,   # the source writes the word "null" for some text results
}

# code, source unit (lower case), multiply by, then add, decimals to keep
CONVERSIONS = [
    ("4548-4", "mmol/mol", 0.09148, 2.152, 1),   # HbA1c, IFCC to NGSP %
    ("2339-0", "mmol/l", 18.016, 0, 1),          # glucose
    ("2345-7", "mmol/l", 18.016, 0, 1),
    ("2093-3", "mmol/l", 38.67, 0, 1),           # cholesterol: total, LDL, HDL
    ("18262-6", "mmol/l", 38.67, 0, 1),
    ("2085-9", "mmol/l", 38.67, 0, 1),
    ("2571-8", "mmol/l", 88.57, 0, 1),           # triglycerides
    ("2160-0", "umol/l", 1 / 88.42, 0, 2),       # creatinine
    ("38483-4", "umol/l", 1 / 88.42, 0, 2),
    ("718-7", "g/l", 0.1, 0, 1),                 # hemoglobin
    ("10834-0", "g/l", 0.1, 0, 1),               # globulin (see also RELABELS)
    ("29463-7", "[lb_av]", 0.45359, 0, 1),       # body weight
    ("29463-7", "lb", 0.45359, 0, 1),
    ("8302-2", "[in_i]", 2.54, 0, 1),            # body height
    ("8302-2", "in", 2.54, 0, 1),
    ("8310-5", "[degf]", 5 / 9, -160 / 9, 1),    # temperature
]

# The label is wrong, not the number: replace the unit and keep the value.
#   Globulin says g/L, but values of 2.0-3.5 are only possible in g/dL.
#   eGFR says mL/min, but the test name says "/1.73 sq M".
# code, unit as written (lower case), true unit, only when the value is below
RELABELS = [
    ("10834-0", "g/l", "g/dL", 10),
    ("33914-3", "ml/min", "mL/min/{1.73_m2}", 1000),
]

# Physically believable limits, in the standard unit. Wide on purpose: they
# catch wrong units and typing errors, not sick patients.
LIMITS = {
    "4548-4": (2, 20),       # HbA1c %
    "2339-0": (10, 2000), "2345-7": (10, 2000),
    "2093-3": (20, 2000), "2571-8": (5, 10000),
    "718-7": (1, 30), "8310-5": (20, 46),
    "8302-2": (20, 280), "29463-7": (0.2, 700),
    "8480-6": (20, 350), "8462-4": (5, 250),
    "8867-4": (0, 400), "9279-1": (0, 150), "2708-6": (0, 100),
}

# Plain words for the codes people ask about most. Other codes are shown as they are.
COMMON_NAMES = {
    "44054006": "type 2 diabetes", "15777000": "prediabetes",
    "59621000": "hypertension", "4548-4": "HbA1c",
    "2339-0": "glucose", "2093-3": "total cholesterol", "39156-5": "body mass index",
    "8480-6": "systolic blood pressure", "8462-4": "diastolic blood pressure",
}

# Products whose source name does not give the ingredients.
BRANDS = {
    "camila": "norethindrone", "errin": "norethindrone", "jolivette": "norethindrone",
    "yaz": "drospirenone / ethinyl estradiol",
    "natazia": "dienogest / estradiol valerate",
    "levora": "ethinyl estradiol / levonorgestrel",
    "seasonique": "ethinyl estradiol / levonorgestrel",
    "trinessa": "ethinyl estradiol / norgestimate",
    "ortho tri-cyclen": "ethinyl estradiol / norgestimate",
    "estrostep fe": "ethinyl estradiol / ferrous fumarate / norethindrone",
    "norinyl": "mestranol / norethindrone",
    "nuvaring": "ethinyl estradiol / etonogestrel",
    "mirena": "levonorgestrel", "kyleena": "levonorgestrel", "liletta": "levonorgestrel",
    "verzenio": "abemaciclib", "pulmozyme": "dornase alfa",
    "glucophage": "metformin", "fortamet": "metformin", "glumetza": "metformin",
}
KEEP_WHOLE = {  # here the "salt" word is part of the generic name
    "sodium chloride", "ferrous sulfate", "calcium carbonate"}
SALTS = (r"hydrochloride|hydrocholoride|hydrobromide|sodium|potassium|calcium|sulfate|acetate|"
         r"bitartrate|tartrate|succinate|maleate|propionate|monohydrate|citrate|besylate|"
         r"human|porcine|modified|macrocrystals")


def generic_name(description):
    """'24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet' -> 'metformin'"""
    if not description:
        return None
    text = re.sub(r"\s+", " ", description.lower()).strip()
    for brand, generic in BRANDS.items():
        if text.startswith(brand):
            return generic
    if text.startswith("vitamin b 12"):
        return "vitamin b12"
    if text.startswith("insulin human isophane 70"):
        return "insulin isophane / insulin regular"
    text = re.sub(r"\[.*?\]", "", text)                          # [Humulin]
    text = re.sub(r"^nda\d+ ", "", text)                         # NDA020503
    text = re.sub(r"^abuse-deterrent ", "", text)
    text = re.sub(r"^[\d.]+ ?(hr|ml|actuat) ", "", text)         # 24 HR, 10 ML, 60 ACTUAT
    parts = re.split(r" / |(?<=[a-z])/(?!actuat)(?=[a-z]{4})", text)
    names = set()
    for part in parts:
        name = re.sub(r"\s+[\d.]+ .*$", "", part).strip()        # strength and form
        name = re.sub(r"\s+(transdermal|oral|injectable|topical)\b.*$", "", name)
        if name not in KEEP_WHOLE:
            name = re.sub(rf"(\s+({SALTS}))+$", "", name)
        names.add(name.strip())
    return " / ".join(sorted(n for n in names if n)) or None
