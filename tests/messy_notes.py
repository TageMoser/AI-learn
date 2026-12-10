"""Hand-written notes in the way people actually talk, NOT in the generator's
phrasing. Used to check how far the free rule-based structuring carries outside
the synthetic data. Each entry: note, expected labour hours, expected depot
hours, expected material codes.

Written without looking at data/generate.py's phrase lists, on purpose.
"""
MESSY = [
    ("ok so the walk-in freezer at the bakery, compressor was dead, swapped it for a new one, "
     "about eight hours all in, poe oil four litres, new drier, nitrogen test was fine, charged nine kilo 449",
     8.0, 0.0, {"KOMP", "POE", "FILT", "KVAV", "R449A"}),
    ("Fan on the evaporator was seized so I put in a new fan motor, two hours", 2.0, 0.0, {"FMOT"}),
    ("leak on the suction line brazed it up, used leak spray to find it, 3 kg of R404A, three hours, "
     "plus I spent half an hour at the depot dumping the old oil", 3.0, 0.5, {"LOD", "LSPR", "R404A"}),
    ("Service visit, cleaned the condenser coil with coil cleaner, checked everything, 2 h", 2.0, 0.0, {"RENG"}),
    ("high pressure alarm, the pressure switch had failed, replaced it, an hour and a half", 1.5, 0.0, {"PRESS"}),
    ("superheat was way off. Changed out the TX valve and the filter drier. Took four hours. "
     "Didn't need any refrigerant.", 4.0, 0.0, {"TXV", "FILT"}),
    ("kompressorn hade gått sönder bytte den mot en ny åtta timmar fyllde fyra liter olja och tio kilo propan",
     8.0, 0.0, {"KOMP", "POE", "R290"}),
    ("läcka vid en lödning på vätskeledningen lödde om den och tryckprovade med kväve fyllde på 3 kilo R449A "
     "två timmar sen en halvtimme på depån", 2.0, 0.5, {"LOD", "KVAV", "R449A"}),
    ("Bytte givare på avfrostningen. 1 timme.", 1.0, 0.0, {"GIV"}),
    ("no leak spray used this time, just reset the alarm, one hour", 1.0, 0.0, set()),
]
