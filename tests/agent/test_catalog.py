from ecom1.agent import catalog

ROWS = [
    {"product_sku": "S1", "record_path": "/proc/catalog/a/S1.json", "brand": "Sika", "series": "Professional",
     "model": "Sika 28T-UV8", "product_name": "Sika ... hybrid Gray 300ml",
     "properties": {"sealant_type": "hybrid sealant", "color_family": "gray", "volume_ml": 300}},
    {"product_sku": "S2", "record_path": "/proc/catalog/a/S2.json", "brand": "Sika", "series": "Professional",
     "model": "Sika 28T-UV8", "product_name": "Sika ... hybrid Gray 280ml",
     "properties": {"sealant_type": "hybrid sealant", "color_family": "gray", "volume_ml": 280, "pack_count": 5}},
]
LINE = "the Sealant from Sika in the Sika Professional Sika 28T-UV8 Sealant line that has"


def test_exact_match_with_units():
    [m] = catalog.resolve(lambda q: ROWS, f"Do you carry {LINE} sealant type hybrid sealant, color family Gray, "
                                          f"and volume 300 ml?")
    assert [v["product_sku"] for v in m.full] == ["S1"] and not m.unmatched


def test_unit_word_tolerated():
    [m] = catalog.resolve(lambda q: ROWS, f"Is {LINE} pack count 5 pcs in the catalogue?")
    assert [v["product_sku"] for v in m.full] == ["S2"]


def test_extra_claim_absent():
    [m] = catalog.resolve(lambda q: ROWS, f"A note claims we stock {LINE} volume 300 ml and has color family red.")
    assert m.full == [] and [v["product_sku"] for v in m.base] == ["S1"] and m.unmatched == ["color family red"]


def test_several_products_and_no_template():
    text = f"How many of these: {LINE} volume 300 ml,{LINE.replace('the Sealant', 'the Sealant', 1)} volume 280 ml?"
    assert [len(m.full) for m in catalog.resolve(lambda q: ROWS, text)] == [1, 1]
    assert catalog.resolve(lambda q: ROWS, "Do you carry metabo cordless 125 grinder?") == []


def test_ampere_and_unlisted_unit_suffixes_match():
    from ecom1.agent.catalog import satisfies
    v = {"properties": {"current_a": 10, "voltage_v": 12, "flow_lpm": 12, "pack_count": 5}}
    assert satisfies(v, "current 10 a") and satisfies(v, "voltage 12 v") and satisfies(v, "flow 12 lpm")
    assert satisfies(v, "pack count 5") and not satisfies(v, "current 12 a")


def test_description_without_leading_article():
    from ecom1.agent import catalog
    ds = catalog.describe("Cleaning Liquid from Mellerud in the Mellerud Concentrate MEL Cleaning Liquid line that has "
                          "volume 500 ml")
    assert [(d.kind, d.brand) for d in ds] == [("cleaning liquid", "Mellerud")]
    ds = catalog.describe("Do you have the Drill from Bosch in the Bosch GSR line in the catalogue?")
    assert [d.kind for d in ds] == ["drill"]


def test_unit_value_fallback_and_line_filtered_sql():
    from ecom1.agent.catalog import Described, satisfies, sql_family
    v = {"properties": {"lumen": 806, "wattage_w": 8, "fitting": "E27"}}
    assert satisfies(v, "luminous flux 806 lm") and not satisfies(v, "luminous flux 1055 lm")
    assert not satisfies(v, "voltage 806 v")
    seen = []
    sql_family(lambda q: seen.append(q) or [], Described("", "adhesive", "Soudal", "Soudal Professional Silirub 388-H8G Adhesive and Glue", []))
    assert "instr(" in seen[0] and "silirub 388-h8g" in seen[0]
