"""Agilent/Keysight 仪器系列识别，供协议选择共用。"""

import re


def spectrum_family(identity):
    manufacturer = identity.manufacturer.upper().strip()
    model = identity.model.upper().replace(" ", "")
    known_vendor = manufacturer == "HP" or any(name in manufacturer for name in ("KEYSIGHT", "AGILENT", "HEWLETT"))
    if not known_vendor:
        return None
    if re.fullmatch(r"N90\d{2}[A-Z]", model):
        return "x_series"
    if re.fullmatch(r"E444\d[A-Z]|E440[1-8][A-Z]|E4411B", model):
        return "psa_esa"
    return None
