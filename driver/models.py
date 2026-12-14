"""SDK model catalog and allowed settings for the selected robot.

HomeDataProduct.product_nickname maps unknown codes to PearlPlus.
Avoid that fallback when building the catalog or writing settings.
"""
import re
from functools import lru_cache

from roborock import const
from roborock.data.code_mappings import SHORT_MODEL_TO_ENUM, RoborockCategory
from roborock.data.v1.v1_clean_modes import (
    CleaningMode, VacuumModesOld, get_clean_modes, get_clean_routes, get_cleaning_mode_options, get_water_modes,
)
from roborock.device_features import DeviceFeatures


S7 = const.ROBOROCK_S7
S8 = const.ROBOROCK_S8
PREFIX = "roborock.vacuum."
MODEL = re.compile(r"roborock\.vacuum\.[a-z0-9_-]{1,24}")
Q_MODELS = (const.ROBOROCK_Q7_TF_PLUS, const.ROBOROCK_Q10)
NICKNAMES = {PREFIX + code: nickname for code, nickname in SHORT_MODEL_TO_ENUM.items()}
OLD_FANS = tuple(m.code for m in VacuumModesOld)
MODES = {1: CleaningMode.VACUUM, 2: CleaningMode.VAC_AND_MOP, 3: CleaningMode.MOP, 4: CleaningMode.CUSTOM}
# Even the S7 and S8 use different lift codes. A carpet sensor alone
# cannot confirm a lifting mechanism or the command format.
CARPET_LIFT = {S7: 1, S8: 3}


def canonical(model):
    return model.lower() if model == const.ROBOROCK_V1 else model


def _titles():
    titles = {PREFIX + code: "Roborock " + code.upper() for code in SHORT_MODEL_TO_ENUM}
    words = {"MAX": "Max", "MAXV": "MaxV", "ULTRA": "Ultra", "PRO": "Pro", "PURE": "Pure",
             "QREVO": "Qrevo", "CURV": "Curv", "MASTER": "Master", "SAROS": "Saros", "T7SPLUS": "T7S+"}
    for key, value in vars(const).items():
        if not isinstance(value, str) or not MODEL.fullmatch(canonical(value)) or value in Q_MODELS:
            continue
        name = key.removeprefix("ROBOROCK_").removeprefix("ROCKROBO_")
        if name == "Q7PLUS":  # Q7 models with different docks share this code.
            continue
        titles[canonical(value)] = "Roborock " + " ".join(words.get(w, w) for w in name.split("_"))
    return titles


MODELS = _titles()


def title(model):
    return MODELS.get(model, "Roborock " + model.removeprefix(PREFIX).upper())


def valid_model(info, product):
    if not product or product.category != RoborockCategory.VACUUM or info.pv != "1.0":
        return False
    model = canonical(product.model)
    return (isinstance(model, str) and MODEL.fullmatch(model) is not None
            and not re.fullmatch(r"(?:sc|ss)[0-9]{2,3}", model.removeprefix(PREFIX)))


def decode(model, flags, extra, ids):
    nickname = NICKNAMES.get(model)
    if nickname is None:
        return None
    return DeviceFeatures.from_feature_flags(flags, extra, ids, nickname)


@lru_cache(maxsize=256)
def baseline(model):
    return decode(model, 0, "", [])


def fan_codes(model, current=None, features=None):
    if model not in MODELS:
        return []
    if type(current) is int and current in OLD_FANS:
        return list(OLD_FANS)
    features = features or baseline(model)
    if features is None:
        # For older models missing from the feature table, check the scale
        # against the get_status value before allowing a write.
        return [101, 102, 103, 104] if type(current) is int and 101 <= current <= 104 else []
    return [m.code for m in get_clean_modes(features) if m.code in (101, 102, 103, 104, 108)]


def water_codes(features):
    if not features or not features.is_support_water_mode:
        return []
    return [m.code for m in get_water_modes(features) if 200 <= m.code <= 203 or 221 <= m.code <= 250]


def routes(features):
    if not features or not features.is_support_water_mode or features.is_water_slide_mode_supported:
        return []
    return sorted(r.code for r in get_clean_routes(features, "us") if r.code in (300, 301, 303, 304))


def modes(features):
    if not routes(features):
        return []
    supported = get_cleaning_mode_options(features)
    return [key for key, value in MODES.items() if value in supported]


def controls(model, status, features):
    """Return writable codes. Keep scales separate even for identical model names."""
    fan, water = status.get("fan_power"), status.get("water_box_mode")
    fans = fan_codes(model, fan, features)
    if type(fan) is not int or fan not in (*fans, 105, 106, 109, 110):
        fans = []
    waters = water_codes(features)
    if type(water) is not int or not waters or fan in OLD_FANS:
        return fans, []
    if features.is_water_slide_mode_supported:
        confirmed = water == 200 or 221 <= water <= 250
    else:
        confirmed = water in (*waters, 204, 209)
    return fans, waters if confirmed else []


def model_catalog():
    """Build the catalog. Status and capability responses refine the available options at runtime."""
    if __package__:
        from . import qseries
    else:
        import qseries
    result = {}
    for model in sorted(MODELS):
        features = baseline(model)
        result[model] = dict(title=title(model), protocol="v1", fans=fan_codes(model),
                             waters=water_codes(features), routes=routes(features),
                             modes=modes(features), carpetLift=CARPET_LIFT.get(model))
    for model in Q_MODELS:
        result[model] = qseries.model_spec(model)
    return result
