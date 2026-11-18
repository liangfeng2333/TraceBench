"""仪器厂商和频谱仪系列识别，供协议选择共用。"""

import re


def is_rohde_schwarz(manufacturer: str) -> bool:
    normalized = re.sub(r"[^A-Z0-9]", "", manufacturer.upper())
    return normalized in {"RS", "RSGMBH"} or normalized.startswith(("ROHDESCHWARZ", "ROHDEANDSCHWARZ"))


def is_rohde_schwarz_spectrum_analyzer(identity) -> bool:
    model = re.sub(r"[\s-]+", "", identity.model.upper())
    return is_rohde_schwarz(identity.manufacturer) and bool(re.fullmatch(
        r"(?:FSV[AR]?|FSWP?|FSP|FSU|FSQ|FSG|FSL|FPL|FPH|FSH|FPC|FPS|FSC)\d+", model
    ))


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
