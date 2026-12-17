"""仪器厂商和频谱仪系列识别，供协议选择共用。"""

import re


# Keysight X-Series Noise Figure command set and N/E/W9069EM0E compatibility list.
_KEYSIGHT_NOISE_FIGURE_MODELS = frozenset({
    "N9000A", "N9010A", "N9020A", "N9030A", "N9038A",
    "N9000B", "N9010B", "N9020B", "N9021B", "N9030B", "N9032B", "N9040B", "N9041B", "N9042B",
    "M9290A", "N8973B", "N8974B", "N8975B", "N8976B", "SPN9003A", "SPN9026A",
})

# The newer K30 manuals share the channel, calibration and trace commands.
_ROHDE_SCHWARZ_K30_MODELS = re.compile(r"(?:FSVA?30(?:\d{2})?|FSWP?\d*|FPS\d*|FSMR30\d{2}|FPL(?:10\d{2})?|ZNL\d+)")


def _instrument_model(identity):
    return re.sub(r"[\s-]+", "", identity.model.upper())


def _is_keysight(manufacturer):
    manufacturer = manufacturer.upper().strip()
    return manufacturer == "HP" or any(name in manufacturer for name in ("KEYSIGHT", "AGILENT", "HEWLETT"))


def is_keysight_noise_figure_analyzer(identity):
    return _is_keysight(identity.manufacturer) and _instrument_model(identity) in _KEYSIGHT_NOISE_FIGURE_MODELS


def is_rohde_schwarz_k30_analyzer(identity):
    return is_rohde_schwarz(identity.manufacturer) and bool(_ROHDE_SCHWARZ_K30_MODELS.fullmatch(_instrument_model(identity)))


def is_rohde_schwarz(manufacturer: str) -> bool:
    normalized = re.sub(r"[^A-Z0-9]", "", manufacturer.upper())
    return normalized in {"RS", "RSGMBH"} or normalized.startswith(("ROHDESCHWARZ", "ROHDEANDSCHWARZ"))


def is_rohde_schwarz_spectrum_analyzer(identity) -> bool:
    model = _instrument_model(identity)
    return is_rohde_schwarz(identity.manufacturer) and bool(re.fullmatch(
        r"(?:FSV[AR]?|FSWP?|FSP|FSU|FSQ|FSG|FSL|FPL|FPH|FSH|FPC|FPS|FSC)\d+", model
    ))


def spectrum_family(identity):
    model = identity.model.upper().replace(" ", "")
    if not _is_keysight(identity.manufacturer):
        return None
    if re.fullmatch(r"N90\d{2}[A-Z]", model):
        return "x_series"
    if re.fullmatch(r"E444\d[A-Z]|E440[1-8][A-Z]|E4411B", model):
        return "psa_esa"
    return None
