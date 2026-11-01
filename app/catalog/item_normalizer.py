import re

from rapidfuzz import fuzz, process

# ═══════════════════════════════════════════════════════════════════════
# ITEM_CATALOG: canonical_id → {display_tamil, display_hindi, display_english,
#                                category, brand_owner}
# ═══════════════════════════════════════════════════════════════════════

ITEM_CATALOG = {
    # ── Grains & flour ──
    "wheat_flour": {
        "display_tamil": "Godhumai maavu",
        "display_hindi": "Gehu ka aata",
        "display_english": "Wheat flour",
        "category": "grains",
        "brand_owner": None,
    },
    "aashirvaad_atta": {
        "display_tamil": "Aashirvaad aatta",
        "display_hindi": "Aashirvaad aata",
        "display_english": "Aashirvaad Atta",
        "category": "grains",
        "brand_owner": "ITC",
    },
    "pillsbury_atta": {
        "display_tamil": "Pillsbury aatta",
        "display_hindi": "Pillsbury aata",
        "display_english": "Pillsbury Atta",
        "category": "grains",
        "brand_owner": "General Mills",
    },
    "annapurna_atta": {
        "display_tamil": "Annapurna aatta",
        "display_hindi": "Annapurna aata",
        "display_english": "Annapurna Atta",
        "category": "grains",
        "brand_owner": "HUL",
    },
    "nature_fresh_atta": {
        "display_tamil": "Nature Fresh aatta",
        "display_hindi": "Nature Fresh aata",
        "display_english": "Nature Fresh Atta",
        "category": "grains",
        "brand_owner": "Cargill",
    },
    "fortune_atta": {
        "display_tamil": "Fortune aatta",
        "display_hindi": "Fortune aata",
        "display_english": "Fortune Atta",
        "category": "grains",
        "brand_owner": "Adani Wilmar",
    },
    "rajdhani_atta": {
        "display_tamil": "Rajdhani aatta",
        "display_hindi": "Rajdhani aata",
        "display_english": "Rajdhani Atta",
        "category": "grains",
        "brand_owner": "Rajdhani",
    },
    "shakti_bhog_atta": {
        "display_tamil": "Shakti Bhog aatta",
        "display_hindi": "Shakti Bhog aata",
        "display_english": "Shakti Bhog Atta",
        "category": "grains",
        "brand_owner": "Shakti Bhog",
    },
    "rice": {
        "display_tamil": "Arisi",
        "display_hindi": "Chawal",
        "display_english": "Rice",
        "category": "grains",
        "brand_owner": None,
    },
    "india_gate_rice": {
        "display_tamil": "India Gate arisi",
        "display_hindi": "India Gate chawal",
        "display_english": "India Gate Rice",
        "category": "grains",
        "brand_owner": "KRBL",
    },
    "daawat_rice": {
        "display_tamil": "Daawat arisi",
        "display_hindi": "Daawat chawal",
        "display_english": "Daawat Rice",
        "category": "grains",
        "brand_owner": "LT Foods",
    },
    "rice_flour": {
        "display_tamil": "Arisi maavu",
        "display_hindi": "Chawal ka aata",
        "display_english": "Rice flour",
        "category": "grains",
        "brand_owner": None,
    },
    "rava": {
        "display_tamil": "Ravai",
        "display_hindi": "Sooji",
        "display_english": "Semolina / Rava",
        "category": "grains",
        "brand_owner": None,
    },
    "maida": {
        "display_tamil": "Maida maavu",
        "display_hindi": "Maida",
        "display_english": "Refined flour / Maida",
        "category": "grains",
        "brand_owner": None,
    },
    "ragi_flour": {
        "display_tamil": "Kezhvaragu maavu",
        "display_hindi": "Ragi ka aata",
        "display_english": "Ragi flour",
        "category": "grains",
        "brand_owner": None,
    },
    "poha": {
        "display_tamil": "Aval",
        "display_hindi": "Poha",
        "display_english": "Flattened rice / Poha",
        "category": "grains",
        "brand_owner": None,
    },
    "broken_wheat": {
        "display_tamil": "Godhuma ravai",
        "display_hindi": "Daliya",
        "display_english": "Broken wheat / Dalia",
        "category": "grains",
        "brand_owner": None,
    },

    # ── Pulses ──
    "toor_dal": {
        "display_tamil": "Thuvaram paruppu",
        "display_hindi": "Arhar dal",
        "display_english": "Toor dal",
        "category": "pulses",
        "brand_owner": None,
    },
    "urad_dal": {
        "display_tamil": "Ulundu paruppu",
        "display_hindi": "Urad dal",
        "display_english": "Urad dal",
        "category": "pulses",
        "brand_owner": None,
    },
    "moong_dal": {
        "display_tamil": "Payatham paruppu",
        "display_hindi": "Moong dal",
        "display_english": "Moong dal",
        "category": "pulses",
        "brand_owner": None,
    },
    "chana_dal": {
        "display_tamil": "Kadalai paruppu",
        "display_hindi": "Chana dal",
        "display_english": "Chana dal",
        "category": "pulses",
        "brand_owner": None,
    },
    "masoor_dal": {
        "display_tamil": "Masoor paruppu",
        "display_hindi": "Masoor dal",
        "display_english": "Masoor dal / Red lentil",
        "category": "pulses",
        "brand_owner": None,
    },
    "rajma": {
        "display_tamil": "Rajma",
        "display_hindi": "Rajma",
        "display_english": "Kidney beans",
        "category": "pulses",
        "brand_owner": None,
    },
    "chickpea": {
        "display_tamil": "Kondakadalai",
        "display_hindi": "Chole / Kabuli chana",
        "display_english": "Chickpeas",
        "category": "pulses",
        "brand_owner": None,
    },
    "tata_sampann_dal": {
        "display_tamil": "Tata Sampann paruppu",
        "display_hindi": "Tata Sampann dal",
        "display_english": "Tata Sampann Dal",
        "category": "pulses",
        "brand_owner": "Tata",
    },

    # ── Oil ──
    "sunflower_oil": {
        "display_tamil": "Sooriyan ennai",
        "display_hindi": "Surajmukhi tel",
        "display_english": "Sunflower oil",
        "category": "oil",
        "brand_owner": None,
    },
    "palm_oil": {
        "display_tamil": "Panai ennai",
        "display_hindi": "Palm tel",
        "display_english": "Palm oil",
        "category": "oil",
        "brand_owner": None,
    },
    "groundnut_oil": {
        "display_tamil": "Nilakadalai ennai",
        "display_hindi": "Mungfali tel",
        "display_english": "Groundnut oil",
        "category": "oil",
        "brand_owner": None,
    },
    "coconut_oil": {
        "display_tamil": "Thengai ennai",
        "display_hindi": "Nariyal tel",
        "display_english": "Coconut oil",
        "category": "oil",
        "brand_owner": None,
    },
    "mustard_oil": {
        "display_tamil": "Kadugu ennai",
        "display_hindi": "Sarson ka tel",
        "display_english": "Mustard oil",
        "category": "oil",
        "brand_owner": None,
    },
    "sesame_oil": {
        "display_tamil": "Nallennai",
        "display_hindi": "Til ka tel",
        "display_english": "Sesame oil",
        "category": "oil",
        "brand_owner": None,
    },
    "fortune_oil": {
        "display_tamil": "Fortune ennai",
        "display_hindi": "Fortune tel",
        "display_english": "Fortune Oil",
        "category": "oil",
        "brand_owner": "Adani Wilmar",
    },
    "saffola_oil": {
        "display_tamil": "Saffola ennai",
        "display_hindi": "Saffola tel",
        "display_english": "Saffola Oil",
        "category": "oil",
        "brand_owner": "Marico",
    },
    "sundrop_oil": {
        "display_tamil": "Sundrop ennai",
        "display_hindi": "Sundrop tel",
        "display_english": "Sundrop Oil",
        "category": "oil",
        "brand_owner": "Agro Tech Foods",
    },
    "dhara_oil": {
        "display_tamil": "Dhara ennai",
        "display_hindi": "Dhara tel",
        "display_english": "Dhara Oil",
        "category": "oil",
        "brand_owner": "Mother Dairy",
    },
    "gemini_oil": {
        "display_tamil": "Gemini ennai",
        "display_hindi": "Gemini tel",
        "display_english": "Gemini Oil",
        "category": "oil",
        "brand_owner": "Cargill",
    },
    "goldwinner_oil": {
        "display_tamil": "Gold Winner ennai",
        "display_hindi": "Gold Winner tel",
        "display_english": "Gold Winner Oil",
        "category": "oil",
        "brand_owner": "Kaleesuwari",
    },
    "idhayam_oil": {
        "display_tamil": "Idhayam ennai",
        "display_hindi": "Idhayam tel",
        "display_english": "Idhayam Oil",
        "category": "oil",
        "brand_owner": "Idhayam",
    },
    "kaleesuwari_oil": {
        "display_tamil": "Kaleesuwari ennai",
        "display_hindi": "Kaleesuwari tel",
        "display_english": "Kaleesuwari Oil",
        "category": "oil",
        "brand_owner": "Kaleesuwari",
    },
    "dalda": {
        "display_tamil": "Dalda",
        "display_hindi": "Dalda vanaspati",
        "display_english": "Dalda Vanaspati",
        "category": "oil",
        "brand_owner": "Bunge",
    },
    "rath_oil": {
        "display_tamil": "Rath ennai",
        "display_hindi": "Rath tel",
        "display_english": "Rath Oil",
        "category": "oil",
        "brand_owner": "Gemini Edibles",
    },
    "postman_oil": {
        "display_tamil": "Postman ennai",
        "display_hindi": "Postman tel",
        "display_english": "Postman Oil",
        "category": "oil",
        "brand_owner": "VVV & Sons",
    },

    # ── Sugar & salt ──
    "sugar": {
        "display_tamil": "Sakkarai",
        "display_hindi": "Cheeni",
        "display_english": "Sugar",
        "category": "sugar_salt",
        "brand_owner": None,
    },
    "jaggery": {
        "display_tamil": "Vellam",
        "display_hindi": "Gur",
        "display_english": "Jaggery",
        "category": "sugar_salt",
        "brand_owner": None,
    },
    "salt": {
        "display_tamil": "Uppu",
        "display_hindi": "Namak",
        "display_english": "Salt",
        "category": "sugar_salt",
        "brand_owner": None,
    },
    "tata_salt": {
        "display_tamil": "Tata uppu",
        "display_hindi": "Tata namak",
        "display_english": "Tata Salt",
        "category": "sugar_salt",
        "brand_owner": "Tata",
    },
    "captain_cook_salt": {
        "display_tamil": "Captain Cook uppu",
        "display_hindi": "Captain Cook namak",
        "display_english": "Captain Cook Salt",
        "category": "sugar_salt",
        "brand_owner": "ITC",
    },
    "annapurna_salt": {
        "display_tamil": "Annapurna uppu",
        "display_hindi": "Annapurna namak",
        "display_english": "Annapurna Salt",
        "category": "sugar_salt",
        "brand_owner": "HUL",
    },

    # ── Condiments & sauces ──
    "kissan_ketchup": {
        "display_tamil": "Kissan ketchup",
        "display_hindi": "Kissan ketchup",
        "display_english": "Kissan Ketchup",
        "category": "condiments",
        "brand_owner": "HUL",
    },
    "maggi_sauce": {
        "display_tamil": "Maggi sauce",
        "display_hindi": "Maggi sauce",
        "display_english": "Maggi Sauce",
        "category": "condiments",
        "brand_owner": "Nestle",
    },
    "tops_sauce": {
        "display_tamil": "Tops sauce",
        "display_hindi": "Tops sauce",
        "display_english": "Tops Sauce",
        "category": "condiments",
        "brand_owner": "Tops",
    },
    "cremica_sauce": {
        "display_tamil": "Cremica sauce",
        "display_hindi": "Cremica sauce",
        "display_english": "Cremica Sauce",
        "category": "condiments",
        "brand_owner": "Cremica",
    },
    "ching_sauce": {
        "display_tamil": "Ching's sauce",
        "display_hindi": "Ching's sauce",
        "display_english": "Ching's Sauce",
        "category": "condiments",
        "brand_owner": "Capital Foods",
    },

    # ── Biscuits ──
    "parle_g_biscuit": {
        "display_tamil": "Parle-G biscuit",
        "display_hindi": "Parle-G biscuit",
        "display_english": "Parle-G Biscuit",
        "category": "snacks",
        "brand_owner": "Parle",
    },
    "parle_monaco": {
        "display_tamil": "Monaco biscuit",
        "display_hindi": "Monaco biscuit",
        "display_english": "Parle Monaco",
        "category": "snacks",
        "brand_owner": "Parle",
    },
    "parle_krackjack": {
        "display_tamil": "KrackJack biscuit",
        "display_hindi": "KrackJack biscuit",
        "display_english": "Parle KrackJack",
        "category": "snacks",
        "brand_owner": "Parle",
    },
    "parle_hide_seek": {
        "display_tamil": "Hide & Seek biscuit",
        "display_hindi": "Hide & Seek biscuit",
        "display_english": "Parle Hide & Seek",
        "category": "snacks",
        "brand_owner": "Parle",
    },
    "parle_20_20": {
        "display_tamil": "Parle 20-20 biscuit",
        "display_hindi": "Parle 20-20 biscuit",
        "display_english": "Parle 20-20",
        "category": "snacks",
        "brand_owner": "Parle",
    },
    "marie_biscuit": {
        "display_tamil": "Marie biscuit",
        "display_hindi": "Marie biscuit",
        "display_english": "Britannia Marie Gold",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "britannia_good_day": {
        "display_tamil": "Good Day biscuit",
        "display_hindi": "Good Day biscuit",
        "display_english": "Britannia Good Day",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "britannia_50_50": {
        "display_tamil": "50-50 biscuit",
        "display_hindi": "50-50 biscuit",
        "display_english": "Britannia 50-50",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "britannia_tiger": {
        "display_tamil": "Tiger biscuit",
        "display_hindi": "Tiger biscuit",
        "display_english": "Britannia Tiger",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "britannia_milk_bikis": {
        "display_tamil": "Milk Bikis biscuit",
        "display_hindi": "Milk Bikis biscuit",
        "display_english": "Britannia Milk Bikis",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "britannia_bourbon": {
        "display_tamil": "Bourbon biscuit",
        "display_hindi": "Bourbon biscuit",
        "display_english": "Britannia Bourbon",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "britannia_nutrichoice": {
        "display_tamil": "NutriChoice biscuit",
        "display_hindi": "NutriChoice biscuit",
        "display_english": "Britannia NutriChoice",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "britannia_digestive": {
        "display_tamil": "Digestive biscuit",
        "display_hindi": "Digestive biscuit",
        "display_english": "Britannia Digestive",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "bourbon_biscuit": {
        "display_tamil": "Bourbon biscuit",
        "display_hindi": "Bourbon biscuit",
        "display_english": "Bourbon Biscuit",
        "category": "snacks",
        "brand_owner": "Britannia",
    },
    "sunfeast_biscuit": {
        "display_tamil": "Sunfeast biscuit",
        "display_hindi": "Sunfeast biscuit",
        "display_english": "Sunfeast Biscuit",
        "category": "snacks",
        "brand_owner": "ITC",
    },
    "sunfeast_dark_fantasy": {
        "display_tamil": "Dark Fantasy biscuit",
        "display_hindi": "Dark Fantasy biscuit",
        "display_english": "Sunfeast Dark Fantasy",
        "category": "snacks",
        "brand_owner": "ITC",
    },
    "sunfeast_mom_magic": {
        "display_tamil": "Mom's Magic biscuit",
        "display_hindi": "Mom's Magic biscuit",
        "display_english": "Sunfeast Mom's Magic",
        "category": "snacks",
        "brand_owner": "ITC",
    },
    "priyagold_biscuit": {
        "display_tamil": "Priyagold biscuit",
        "display_hindi": "Priyagold biscuit",
        "display_english": "Priyagold Biscuit",
        "category": "snacks",
        "brand_owner": "Priyagold",
    },
    "oreo": {
        "display_tamil": "Oreo biscuit",
        "display_hindi": "Oreo biscuit",
        "display_english": "Oreo",
        "category": "snacks",
        "brand_owner": "Mondelez",
    },
    "biscuit": {
        "display_tamil": "Biscuit",
        "display_hindi": "Biscuit",
        "display_english": "Biscuit (generic)",
        "category": "snacks",
        "brand_owner": None,
    },

    # ── Chips & namkeen ──
    "lays_chips": {
        "display_tamil": "Lay's chips",
        "display_hindi": "Lay's chips",
        "display_english": "Lay's Chips",
        "category": "snacks",
        "brand_owner": "PepsiCo",
    },
    "kurkure": {
        "display_tamil": "Kurkure",
        "display_hindi": "Kurkure",
        "display_english": "Kurkure",
        "category": "snacks",
        "brand_owner": "PepsiCo",
    },
    "bingo_chips": {
        "display_tamil": "Bingo chips",
        "display_hindi": "Bingo chips",
        "display_english": "Bingo Chips",
        "category": "snacks",
        "brand_owner": "ITC",
    },
    "uncle_chipps": {
        "display_tamil": "Uncle Chipps",
        "display_hindi": "Uncle Chipps",
        "display_english": "Uncle Chipps",
        "category": "snacks",
        "brand_owner": "PepsiCo",
    },
    "haldiram": {
        "display_tamil": "Haldiram's namkeen",
        "display_hindi": "Haldiram's namkeen",
        "display_english": "Haldiram's",
        "category": "snacks",
        "brand_owner": "Haldiram",
    },
    "bikaji": {
        "display_tamil": "Bikaji namkeen",
        "display_hindi": "Bikaji namkeen",
        "display_english": "Bikaji",
        "category": "snacks",
        "brand_owner": "Bikaji",
    },
    "chips": {
        "display_tamil": "Chips",
        "display_hindi": "Chips",
        "display_english": "Chips (generic)",
        "category": "snacks",
        "brand_owner": None,
    },
    "mixture": {
        "display_tamil": "Mixture",
        "display_hindi": "Mixture",
        "display_english": "Mixture",
        "category": "snacks",
        "brand_owner": None,
    },
    "murukku": {
        "display_tamil": "Murukku",
        "display_hindi": "Murukku",
        "display_english": "Murukku",
        "category": "snacks",
        "brand_owner": None,
    },

    # ── Noodles & ready to eat ──
    "maggi": {
        "display_tamil": "Maggi noodles",
        "display_hindi": "Maggi noodles",
        "display_english": "Maggi Noodles",
        "category": "noodles",
        "brand_owner": "Nestle",
    },
    "maggi_masala": {
        "display_tamil": "Maggi masala noodles",
        "display_hindi": "Maggi masala noodles",
        "display_english": "Maggi Masala",
        "category": "noodles",
        "brand_owner": "Nestle",
    },
    "yippee_noodles": {
        "display_tamil": "Yippee noodles",
        "display_hindi": "Yippee noodles",
        "display_english": "Sunfeast Yippee",
        "category": "noodles",
        "brand_owner": "ITC",
    },
    "top_ramen": {
        "display_tamil": "Top Ramen noodles",
        "display_hindi": "Top Ramen noodles",
        "display_english": "Top Ramen",
        "category": "noodles",
        "brand_owner": "Nissin",
    },
    "wai_wai": {
        "display_tamil": "Wai Wai noodles",
        "display_hindi": "Wai Wai noodles",
        "display_english": "Wai Wai",
        "category": "noodles",
        "brand_owner": "CG Foods",
    },
    "ching_noodles": {
        "display_tamil": "Ching's noodles",
        "display_hindi": "Ching's noodles",
        "display_english": "Ching's Noodles",
        "category": "noodles",
        "brand_owner": "Capital Foods",
    },
    "knorr_soup": {
        "display_tamil": "Knorr soup",
        "display_hindi": "Knorr soup",
        "display_english": "Knorr Soup",
        "category": "noodles",
        "brand_owner": "HUL",
    },
    "mtr_ready_mix": {
        "display_tamil": "MTR ready mix",
        "display_hindi": "MTR ready mix",
        "display_english": "MTR Ready Mix",
        "category": "noodles",
        "brand_owner": "MTR",
    },
    "gits_mix": {
        "display_tamil": "Gits mix",
        "display_hindi": "Gits mix",
        "display_english": "Gits Mix",
        "category": "noodles",
        "brand_owner": "Gits",
    },
    "itc_kitchens": {
        "display_tamil": "ITC Kitchens",
        "display_hindi": "ITC Kitchens",
        "display_english": "ITC Kitchens of India",
        "category": "noodles",
        "brand_owner": "ITC",
    },

    # ── Soaps ──
    "bath_soap": {
        "display_tamil": "Kuliyal soap",
        "display_hindi": "Nahane ka sabun",
        "display_english": "Bath soap",
        "category": "soap",
        "brand_owner": None,
    },
    "lux_soap": {
        "display_tamil": "Lux soap",
        "display_hindi": "Lux sabun",
        "display_english": "Lux Soap",
        "category": "soap",
        "brand_owner": "HUL",
    },
    "lifebuoy_soap": {
        "display_tamil": "Lifebuoy soap",
        "display_hindi": "Lifebuoy sabun",
        "display_english": "Lifebuoy Soap",
        "category": "soap",
        "brand_owner": "HUL",
    },
    "dove_soap": {
        "display_tamil": "Dove soap",
        "display_hindi": "Dove sabun",
        "display_english": "Dove Soap",
        "category": "soap",
        "brand_owner": "HUL",
    },
    "pears_soap": {
        "display_tamil": "Pears soap",
        "display_hindi": "Pears sabun",
        "display_english": "Pears Soap",
        "category": "soap",
        "brand_owner": "HUL",
    },
    "hamam_soap": {
        "display_tamil": "Hamam soap",
        "display_hindi": "Hamam sabun",
        "display_english": "Hamam Soap",
        "category": "soap",
        "brand_owner": "HUL",
    },
    "santoor_soap": {
        "display_tamil": "Santoor soap",
        "display_hindi": "Santoor sabun",
        "display_english": "Santoor Soap",
        "category": "soap",
        "brand_owner": "Wipro",
    },
    "cinthol_soap": {
        "display_tamil": "Cinthol soap",
        "display_hindi": "Cinthol sabun",
        "display_english": "Cinthol Soap",
        "category": "soap",
        "brand_owner": "Godrej",
    },
    "godrej_no1_soap": {
        "display_tamil": "Godrej No.1 soap",
        "display_hindi": "Godrej No.1 sabun",
        "display_english": "Godrej No.1 Soap",
        "category": "soap",
        "brand_owner": "Godrej",
    },
    "dettol_soap": {
        "display_tamil": "Dettol soap",
        "display_hindi": "Dettol sabun",
        "display_english": "Dettol Soap",
        "category": "soap",
        "brand_owner": "Reckitt",
    },
    "savlon_soap": {
        "display_tamil": "Savlon soap",
        "display_hindi": "Savlon sabun",
        "display_english": "Savlon Soap",
        "category": "soap",
        "brand_owner": "ITC",
    },
    "nirma_soap": {
        "display_tamil": "Nirma soap",
        "display_hindi": "Nirma sabun",
        "display_english": "Nirma Soap",
        "category": "soap",
        "brand_owner": "Nirma",
    },
    "medimix_soap": {
        "display_tamil": "Medimix soap",
        "display_hindi": "Medimix sabun",
        "display_english": "Medimix Soap",
        "category": "soap",
        "brand_owner": "Cholayil",
    },
    "mysore_sandal_soap": {
        "display_tamil": "Mysore Sandal soap",
        "display_hindi": "Mysore Sandal sabun",
        "display_english": "Mysore Sandal Soap",
        "category": "soap",
        "brand_owner": "KSDL",
    },
    "margo_soap": {
        "display_tamil": "Margo soap",
        "display_hindi": "Margo sabun",
        "display_english": "Margo Soap",
        "category": "soap",
        "brand_owner": "Henkel",
    },

    # ── Detergent & cleaning ──
    "detergent": {
        "display_tamil": "Thuvalai powder",
        "display_hindi": "Dhulai powder",
        "display_english": "Detergent",
        "category": "detergent",
        "brand_owner": None,
    },
    "surf_excel_detergent": {
        "display_tamil": "Surf Excel",
        "display_hindi": "Surf Excel",
        "display_english": "Surf Excel",
        "category": "detergent",
        "brand_owner": "HUL",
    },
    "ariel_detergent": {
        "display_tamil": "Ariel",
        "display_hindi": "Ariel",
        "display_english": "Ariel Detergent",
        "category": "detergent",
        "brand_owner": "P&G",
    },
    "tide_detergent": {
        "display_tamil": "Tide",
        "display_hindi": "Tide",
        "display_english": "Tide Detergent",
        "category": "detergent",
        "brand_owner": "P&G",
    },
    "rin_detergent": {
        "display_tamil": "Rin",
        "display_hindi": "Rin",
        "display_english": "Rin Detergent",
        "category": "detergent",
        "brand_owner": "HUL",
    },
    "wheel_detergent": {
        "display_tamil": "Wheel",
        "display_hindi": "Wheel",
        "display_english": "Wheel Detergent",
        "category": "detergent",
        "brand_owner": "HUL",
    },
    "nirma_detergent": {
        "display_tamil": "Nirma",
        "display_hindi": "Nirma",
        "display_english": "Nirma Detergent",
        "category": "detergent",
        "brand_owner": "Nirma",
    },
    "ghadi_detergent": {
        "display_tamil": "Ghadi",
        "display_hindi": "Ghadi",
        "display_english": "Ghadi Detergent",
        "category": "detergent",
        "brand_owner": "RSPL",
    },
    "henko_detergent": {
        "display_tamil": "Henko",
        "display_hindi": "Henko",
        "display_english": "Henko Detergent",
        "category": "detergent",
        "brand_owner": "Henkel",
    },
    "vim_dish": {
        "display_tamil": "Vim paathiram soap",
        "display_hindi": "Vim bartan sabun",
        "display_english": "Vim Dishwash",
        "category": "detergent",
        "brand_owner": "HUL",
    },
    "pril_dish": {
        "display_tamil": "Pril paathiram liquid",
        "display_hindi": "Pril bartan liquid",
        "display_english": "Pril Dishwash",
        "category": "detergent",
        "brand_owner": "Henkel",
    },
    "colin_cleaner": {
        "display_tamil": "Colin glass cleaner",
        "display_hindi": "Colin glass cleaner",
        "display_english": "Colin Glass Cleaner",
        "category": "detergent",
        "brand_owner": "Reckitt",
    },
    "harpic": {
        "display_tamil": "Harpic toilet cleaner",
        "display_hindi": "Harpic toilet cleaner",
        "display_english": "Harpic",
        "category": "detergent",
        "brand_owner": "Reckitt",
    },
    "lizol": {
        "display_tamil": "Lizol floor cleaner",
        "display_hindi": "Lizol floor cleaner",
        "display_english": "Lizol",
        "category": "detergent",
        "brand_owner": "Reckitt",
    },

    # ── Shampoo & personal care ──
    "shampoo": {
        "display_tamil": "Shampoo",
        "display_hindi": "Shampoo",
        "display_english": "Shampoo (generic)",
        "category": "personal_care",
        "brand_owner": None,
    },
    "sunsilk_shampoo": {
        "display_tamil": "Sunsilk shampoo",
        "display_hindi": "Sunsilk shampoo",
        "display_english": "Sunsilk Shampoo",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "clinic_plus_shampoo": {
        "display_tamil": "Clinic Plus shampoo",
        "display_hindi": "Clinic Plus shampoo",
        "display_english": "Clinic Plus Shampoo",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "dove_shampoo": {
        "display_tamil": "Dove shampoo",
        "display_hindi": "Dove shampoo",
        "display_english": "Dove Shampoo",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "head_shoulders": {
        "display_tamil": "Head & Shoulders shampoo",
        "display_hindi": "Head & Shoulders shampoo",
        "display_english": "Head & Shoulders",
        "category": "personal_care",
        "brand_owner": "P&G",
    },
    "pantene_shampoo": {
        "display_tamil": "Pantene shampoo",
        "display_hindi": "Pantene shampoo",
        "display_english": "Pantene Shampoo",
        "category": "personal_care",
        "brand_owner": "P&G",
    },
    "tresemme_shampoo": {
        "display_tamil": "TRESemme shampoo",
        "display_hindi": "TRESemme shampoo",
        "display_english": "TRESemme Shampoo",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "meera_shampoo": {
        "display_tamil": "Meera shampoo",
        "display_hindi": "Meera shampoo",
        "display_english": "Meera Shampoo",
        "category": "personal_care",
        "brand_owner": "CavinKare",
    },
    "chik_shampoo": {
        "display_tamil": "Chik shampoo",
        "display_hindi": "Chik shampoo",
        "display_english": "Chik Shampoo",
        "category": "personal_care",
        "brand_owner": "CavinKare",
    },
    "toothpaste": {
        "display_tamil": "Pal paste",
        "display_hindi": "Toothpaste",
        "display_english": "Toothpaste (generic)",
        "category": "personal_care",
        "brand_owner": None,
    },
    "colgate": {
        "display_tamil": "Colgate paste",
        "display_hindi": "Colgate paste",
        "display_english": "Colgate",
        "category": "personal_care",
        "brand_owner": "Colgate-Palmolive",
    },
    "pepsodent": {
        "display_tamil": "Pepsodent paste",
        "display_hindi": "Pepsodent paste",
        "display_english": "Pepsodent",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "closeup": {
        "display_tamil": "Closeup paste",
        "display_hindi": "Closeup paste",
        "display_english": "Closeup",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "dabur_red": {
        "display_tamil": "Dabur Red paste",
        "display_hindi": "Dabur Red paste",
        "display_english": "Dabur Red Paste",
        "category": "personal_care",
        "brand_owner": "Dabur",
    },
    "fair_lovely": {
        "display_tamil": "Glow & Lovely cream",
        "display_hindi": "Glow & Lovely cream",
        "display_english": "Glow & Lovely",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "vaseline": {
        "display_tamil": "Vaseline cream",
        "display_hindi": "Vaseline cream",
        "display_english": "Vaseline",
        "category": "personal_care",
        "brand_owner": "HUL",
    },
    "navratna_oil": {
        "display_tamil": "Navratna ennai",
        "display_hindi": "Navratna tel",
        "display_english": "Navratna Oil",
        "category": "personal_care",
        "brand_owner": "Emami",
    },
    "parachute_hair_oil": {
        "display_tamil": "Parachute thengai ennai",
        "display_hindi": "Parachute nariyal tel",
        "display_english": "Parachute Hair Oil",
        "category": "personal_care",
        "brand_owner": "Marico",
    },
    "johnsons_baby": {
        "display_tamil": "Johnson's Baby",
        "display_hindi": "Johnson's Baby",
        "display_english": "Johnson's Baby",
        "category": "personal_care",
        "brand_owner": "J&J",
    },

    # ── Dairy ──
    "milk": {
        "display_tamil": "Paal",
        "display_hindi": "Doodh",
        "display_english": "Milk",
        "category": "dairy",
        "brand_owner": None,
    },
    "curd": {
        "display_tamil": "Thayir",
        "display_hindi": "Dahi",
        "display_english": "Curd / Yogurt",
        "category": "dairy",
        "brand_owner": None,
    },
    "butter": {
        "display_tamil": "Vennai",
        "display_hindi": "Makhan",
        "display_english": "Butter",
        "category": "dairy",
        "brand_owner": None,
    },
    "ghee": {
        "display_tamil": "Nei",
        "display_hindi": "Ghee",
        "display_english": "Ghee",
        "category": "dairy",
        "brand_owner": None,
    },
    "paneer": {
        "display_tamil": "Paneer",
        "display_hindi": "Paneer",
        "display_english": "Paneer / Cottage cheese",
        "category": "dairy",
        "brand_owner": None,
    },
    "amul_butter": {
        "display_tamil": "Amul vennai",
        "display_hindi": "Amul makhan",
        "display_english": "Amul Butter",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "amul_ghee": {
        "display_tamil": "Amul nei",
        "display_hindi": "Amul ghee",
        "display_english": "Amul Ghee",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "amul_milk": {
        "display_tamil": "Amul paal",
        "display_hindi": "Amul doodh",
        "display_english": "Amul Milk",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "amul_cheese": {
        "display_tamil": "Amul cheese",
        "display_hindi": "Amul cheese",
        "display_english": "Amul Cheese",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "amul_paneer": {
        "display_tamil": "Amul paneer",
        "display_hindi": "Amul paneer",
        "display_english": "Amul Paneer",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "amul_curd": {
        "display_tamil": "Amul thayir",
        "display_hindi": "Amul dahi",
        "display_english": "Amul Curd",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "amul_lassi": {
        "display_tamil": "Amul lassi",
        "display_hindi": "Amul lassi",
        "display_english": "Amul Lassi",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "amul_ice_cream": {
        "display_tamil": "Amul ice cream",
        "display_hindi": "Amul ice cream",
        "display_english": "Amul Ice Cream",
        "category": "dairy",
        "brand_owner": "Amul",
    },
    "nandini_milk": {
        "display_tamil": "Nandini paal",
        "display_hindi": "Nandini doodh",
        "display_english": "Nandini Milk",
        "category": "dairy",
        "brand_owner": "KMF",
    },
    "aavin_milk": {
        "display_tamil": "Aavin paal",
        "display_hindi": "Aavin doodh",
        "display_english": "Aavin Milk",
        "category": "dairy",
        "brand_owner": "Aavin",
    },
    "milma_milk": {
        "display_tamil": "Milma paal",
        "display_hindi": "Milma doodh",
        "display_english": "Milma Milk",
        "category": "dairy",
        "brand_owner": "Milma",
    },
    "vijaya_milk": {
        "display_tamil": "Vijaya paal",
        "display_hindi": "Vijaya doodh",
        "display_english": "Vijaya Milk",
        "category": "dairy",
        "brand_owner": "Vijaya",
    },
    "mother_dairy": {
        "display_tamil": "Mother Dairy paal",
        "display_hindi": "Mother Dairy doodh",
        "display_english": "Mother Dairy",
        "category": "dairy",
        "brand_owner": "Mother Dairy",
    },
    "nestle_milkmaid": {
        "display_tamil": "Milkmaid",
        "display_hindi": "Milkmaid",
        "display_english": "Nestle Milkmaid",
        "category": "dairy",
        "brand_owner": "Nestle",
    },

    # ── Spices & masala ──
    "turmeric": {
        "display_tamil": "Manjal",
        "display_hindi": "Haldi",
        "display_english": "Turmeric",
        "category": "spices",
        "brand_owner": None,
    },
    "chili_powder": {
        "display_tamil": "Milagai podi",
        "display_hindi": "Lal mirch powder",
        "display_english": "Chili powder",
        "category": "spices",
        "brand_owner": None,
    },
    "pepper": {
        "display_tamil": "Milagu",
        "display_hindi": "Kali mirch",
        "display_english": "Black pepper",
        "category": "spices",
        "brand_owner": None,
    },
    "cumin": {
        "display_tamil": "Jeeragam",
        "display_hindi": "Jeera",
        "display_english": "Cumin",
        "category": "spices",
        "brand_owner": None,
    },
    "coriander_powder": {
        "display_tamil": "Malli podi",
        "display_hindi": "Dhaniya powder",
        "display_english": "Coriander powder",
        "category": "spices",
        "brand_owner": None,
    },
    "garam_masala": {
        "display_tamil": "Garam masala",
        "display_hindi": "Garam masala",
        "display_english": "Garam masala",
        "category": "spices",
        "brand_owner": None,
    },
    "mustard_seeds": {
        "display_tamil": "Kadugu",
        "display_hindi": "Rai",
        "display_english": "Mustard seeds",
        "category": "spices",
        "brand_owner": None,
    },
    "mdh_masala": {
        "display_tamil": "MDH masala",
        "display_hindi": "MDH masala",
        "display_english": "MDH Masala",
        "category": "spices",
        "brand_owner": "MDH",
    },
    "everest_masala": {
        "display_tamil": "Everest masala",
        "display_hindi": "Everest masala",
        "display_english": "Everest Masala",
        "category": "spices",
        "brand_owner": "Everest",
    },
    "catch_masala": {
        "display_tamil": "Catch masala",
        "display_hindi": "Catch masala",
        "display_english": "Catch Masala",
        "category": "spices",
        "brand_owner": "Catch",
    },
    "tata_sampann_masala": {
        "display_tamil": "Tata Sampann masala",
        "display_hindi": "Tata Sampann masala",
        "display_english": "Tata Sampann Masala",
        "category": "spices",
        "brand_owner": "Tata",
    },
    "sakthi_masala": {
        "display_tamil": "Sakthi masala",
        "display_hindi": "Sakthi masala",
        "display_english": "Sakthi Masala",
        "category": "spices",
        "brand_owner": "Sakthi",
    },
    "eastern_masala": {
        "display_tamil": "Eastern masala",
        "display_hindi": "Eastern masala",
        "display_english": "Eastern Masala",
        "category": "spices",
        "brand_owner": "Eastern",
    },
    "aachi_masala": {
        "display_tamil": "Aachi masala",
        "display_hindi": "Aachi masala",
        "display_english": "Aachi Masala",
        "category": "spices",
        "brand_owner": "Aachi",
    },
    "triple_seven_masala": {
        "display_tamil": "777 masala",
        "display_hindi": "777 masala",
        "display_english": "777 Masala",
        "category": "spices",
        "brand_owner": "777",
    },
    "priya_masala": {
        "display_tamil": "Priya masala",
        "display_hindi": "Priya masala",
        "display_english": "Priya Masala",
        "category": "spices",
        "brand_owner": "Priya",
    },
    "sunrise_masala": {
        "display_tamil": "Sunrise masala",
        "display_hindi": "Sunrise masala",
        "display_english": "Sunrise Masala",
        "category": "spices",
        "brand_owner": "ITC",
    },

    # ── Beverages (tea/coffee/health) ──
    "tea": {
        "display_tamil": "Tea thool",
        "display_hindi": "Chai patti",
        "display_english": "Tea",
        "category": "beverages",
        "brand_owner": None,
    },
    "coffee": {
        "display_tamil": "Kaapi thool",
        "display_hindi": "Coffee powder",
        "display_english": "Coffee",
        "category": "beverages",
        "brand_owner": None,
    },
    "tata_tea": {
        "display_tamil": "Tata Tea",
        "display_hindi": "Tata Tea",
        "display_english": "Tata Tea",
        "category": "beverages",
        "brand_owner": "Tata",
    },
    "red_label_tea": {
        "display_tamil": "Red Label tea",
        "display_hindi": "Red Label chai",
        "display_english": "Red Label Tea",
        "category": "beverages",
        "brand_owner": "HUL",
    },
    "taj_mahal_tea": {
        "display_tamil": "Taj Mahal tea",
        "display_hindi": "Taj Mahal chai",
        "display_english": "Taj Mahal Tea",
        "category": "beverages",
        "brand_owner": "HUL",
    },
    "brooke_bond_tea": {
        "display_tamil": "Brooke Bond tea",
        "display_hindi": "Brooke Bond chai",
        "display_english": "Brooke Bond Tea",
        "category": "beverages",
        "brand_owner": "HUL",
    },
    "wagh_bakri_tea": {
        "display_tamil": "Wagh Bakri tea",
        "display_hindi": "Wagh Bakri chai",
        "display_english": "Wagh Bakri Tea",
        "category": "beverages",
        "brand_owner": "Wagh Bakri",
    },
    "society_tea": {
        "display_tamil": "Society tea",
        "display_hindi": "Society chai",
        "display_english": "Society Tea",
        "category": "beverages",
        "brand_owner": "Hasmukhrai",
    },
    "bru_coffee": {
        "display_tamil": "Bru kaapi",
        "display_hindi": "Bru coffee",
        "display_english": "Bru Coffee",
        "category": "beverages",
        "brand_owner": "HUL",
    },
    "nescafe": {
        "display_tamil": "Nescafe kaapi",
        "display_hindi": "Nescafe coffee",
        "display_english": "Nescafe",
        "category": "beverages",
        "brand_owner": "Nestle",
    },
    "sunrise_coffee": {
        "display_tamil": "Sunrise kaapi",
        "display_hindi": "Sunrise coffee",
        "display_english": "Sunrise Coffee",
        "category": "beverages",
        "brand_owner": "ITC",
    },
    "cothas_coffee": {
        "display_tamil": "Cothas kaapi",
        "display_hindi": "Cothas coffee",
        "display_english": "Cothas Coffee",
        "category": "beverages",
        "brand_owner": "Cothas",
    },
    "narasus_coffee": {
        "display_tamil": "Narasus kaapi",
        "display_hindi": "Narasus coffee",
        "display_english": "Narasu's Coffee",
        "category": "beverages",
        "brand_owner": "Narasus",
    },
    "leo_coffee": {
        "display_tamil": "Leo kaapi",
        "display_hindi": "Leo coffee",
        "display_english": "Leo Coffee",
        "category": "beverages",
        "brand_owner": "Leo",
    },
    "horlicks": {
        "display_tamil": "Horlicks",
        "display_hindi": "Horlicks",
        "display_english": "Horlicks",
        "category": "beverages",
        "brand_owner": "HUL",
    },
    "boost": {
        "display_tamil": "Boost",
        "display_hindi": "Boost",
        "display_english": "Boost",
        "category": "beverages",
        "brand_owner": "HUL",
    },
    "bournvita": {
        "display_tamil": "Bournvita",
        "display_hindi": "Bournvita",
        "display_english": "Bournvita",
        "category": "beverages",
        "brand_owner": "Mondelez",
    },
    "complan": {
        "display_tamil": "Complan",
        "display_hindi": "Complan",
        "display_english": "Complan",
        "category": "beverages",
        "brand_owner": "Zydus",
    },
    "glucon_d": {
        "display_tamil": "Glucon-D",
        "display_hindi": "Glucon-D",
        "display_english": "Glucon-D",
        "category": "beverages",
        "brand_owner": "Zydus",
    },
    "milo": {
        "display_tamil": "Milo",
        "display_hindi": "Milo",
        "display_english": "Milo",
        "category": "beverages",
        "brand_owner": "Nestle",
    },

    # ── Cold drinks & water ──
    "coca_cola": {
        "display_tamil": "Coca-Cola",
        "display_hindi": "Coca-Cola",
        "display_english": "Coca-Cola",
        "category": "cold_drinks",
        "brand_owner": "Coca-Cola",
    },
    "pepsi": {
        "display_tamil": "Pepsi",
        "display_hindi": "Pepsi",
        "display_english": "Pepsi",
        "category": "cold_drinks",
        "brand_owner": "PepsiCo",
    },
    "sprite": {
        "display_tamil": "Sprite",
        "display_hindi": "Sprite",
        "display_english": "Sprite",
        "category": "cold_drinks",
        "brand_owner": "Coca-Cola",
    },
    "limca": {
        "display_tamil": "Limca",
        "display_hindi": "Limca",
        "display_english": "Limca",
        "category": "cold_drinks",
        "brand_owner": "Coca-Cola",
    },
    "thums_up": {
        "display_tamil": "Thums Up",
        "display_hindi": "Thums Up",
        "display_english": "Thums Up",
        "category": "cold_drinks",
        "brand_owner": "Coca-Cola",
    },
    "fanta": {
        "display_tamil": "Fanta",
        "display_hindi": "Fanta",
        "display_english": "Fanta",
        "category": "cold_drinks",
        "brand_owner": "Coca-Cola",
    },
    "maaza": {
        "display_tamil": "Maaza",
        "display_hindi": "Maaza",
        "display_english": "Maaza",
        "category": "cold_drinks",
        "brand_owner": "Coca-Cola",
    },
    "frooti": {
        "display_tamil": "Frooti",
        "display_hindi": "Frooti",
        "display_english": "Frooti",
        "category": "cold_drinks",
        "brand_owner": "Parle Agro",
    },
    "slice": {
        "display_tamil": "Slice",
        "display_hindi": "Slice",
        "display_english": "Slice",
        "category": "cold_drinks",
        "brand_owner": "PepsiCo",
    },
    "real_juice": {
        "display_tamil": "Real juice",
        "display_hindi": "Real juice",
        "display_english": "Real Juice",
        "category": "cold_drinks",
        "brand_owner": "Dabur",
    },
    "b_natural": {
        "display_tamil": "B Natural juice",
        "display_hindi": "B Natural juice",
        "display_english": "B Natural",
        "category": "cold_drinks",
        "brand_owner": "ITC",
    },
    "mountain_dew": {
        "display_tamil": "Mountain Dew",
        "display_hindi": "Mountain Dew",
        "display_english": "Mountain Dew",
        "category": "cold_drinks",
        "brand_owner": "PepsiCo",
    },
    "seven_up": {
        "display_tamil": "7 Up",
        "display_hindi": "7 Up",
        "display_english": "7 Up",
        "category": "cold_drinks",
        "brand_owner": "PepsiCo",
    },
    "appy_fizz": {
        "display_tamil": "Appy Fizz",
        "display_hindi": "Appy Fizz",
        "display_english": "Appy Fizz",
        "category": "cold_drinks",
        "brand_owner": "Parle Agro",
    },
    "bisleri": {
        "display_tamil": "Bisleri thanni",
        "display_hindi": "Bisleri paani",
        "display_english": "Bisleri Water",
        "category": "cold_drinks",
        "brand_owner": "Bisleri",
    },
    "kinley": {
        "display_tamil": "Kinley thanni",
        "display_hindi": "Kinley paani",
        "display_english": "Kinley Water",
        "category": "cold_drinks",
        "brand_owner": "Coca-Cola",
    },
    "aquafina": {
        "display_tamil": "Aquafina thanni",
        "display_hindi": "Aquafina paani",
        "display_english": "Aquafina Water",
        "category": "cold_drinks",
        "brand_owner": "PepsiCo",
    },
    "bailley": {
        "display_tamil": "Bailley thanni",
        "display_hindi": "Bailley paani",
        "display_english": "Bailley Water",
        "category": "cold_drinks",
        "brand_owner": "Parle Agro",
    },

    # ── Chocolate ──
    "dairy_milk": {
        "display_tamil": "Dairy Milk chocolate",
        "display_hindi": "Dairy Milk chocolate",
        "display_english": "Cadbury Dairy Milk",
        "category": "chocolate",
        "brand_owner": "Mondelez",
    },
    "kitkat": {
        "display_tamil": "KitKat chocolate",
        "display_hindi": "KitKat chocolate",
        "display_english": "KitKat",
        "category": "chocolate",
        "brand_owner": "Nestle",
    },
    "munch": {
        "display_tamil": "Munch chocolate",
        "display_hindi": "Munch chocolate",
        "display_english": "Nestle Munch",
        "category": "chocolate",
        "brand_owner": "Nestle",
    },
    "five_star": {
        "display_tamil": "Five Star chocolate",
        "display_hindi": "Five Star chocolate",
        "display_english": "Cadbury 5 Star",
        "category": "chocolate",
        "brand_owner": "Mondelez",
    },
    "perk": {
        "display_tamil": "Perk chocolate",
        "display_hindi": "Perk chocolate",
        "display_english": "Cadbury Perk",
        "category": "chocolate",
        "brand_owner": "Mondelez",
    },
    "gems": {
        "display_tamil": "Gems chocolate",
        "display_hindi": "Gems chocolate",
        "display_english": "Cadbury Gems",
        "category": "chocolate",
        "brand_owner": "Mondelez",
    },
    "melody": {
        "display_tamil": "Melody toffee",
        "display_hindi": "Melody toffee",
        "display_english": "Parle Melody",
        "category": "chocolate",
        "brand_owner": "Parle",
    },
    "eclairs": {
        "display_tamil": "Eclairs toffee",
        "display_hindi": "Eclairs toffee",
        "display_english": "Cadbury Eclairs",
        "category": "chocolate",
        "brand_owner": "Mondelez",
    },

    # ── Baby & health ──
    "cerelac": {
        "display_tamil": "Cerelac baby food",
        "display_hindi": "Cerelac baby food",
        "display_english": "Nestle Cerelac",
        "category": "baby_health",
        "brand_owner": "Nestle",
    },
    "farex": {
        "display_tamil": "Farex baby food",
        "display_hindi": "Farex baby food",
        "display_english": "Farex",
        "category": "baby_health",
        "brand_owner": "Raptakos",
    },
    "nestum": {
        "display_tamil": "Nestum baby cereal",
        "display_hindi": "Nestum baby cereal",
        "display_english": "Nestle Nestum",
        "category": "baby_health",
        "brand_owner": "Nestle",
    },
    "dettol_antiseptic": {
        "display_tamil": "Dettol antiseptic liquid",
        "display_hindi": "Dettol antiseptic liquid",
        "display_english": "Dettol Antiseptic",
        "category": "baby_health",
        "brand_owner": "Reckitt",
    },
    "johnsons_baby_powder": {
        "display_tamil": "Johnson's Baby Powder",
        "display_hindi": "Johnson's Baby Powder",
        "display_english": "Johnson's Baby Powder",
        "category": "baby_health",
        "brand_owner": "J&J",
    },

    # ── Tobacco ──
    "vimal_pan_masala": {
        "display_tamil": "Vimal pan masala",
        "display_hindi": "Vimal pan masala",
        "display_english": "Vimal Pan Masala",
        "category": "tobacco",
        "brand_owner": "Vimal",
    },
    "rajnigandha": {
        "display_tamil": "Rajnigandha",
        "display_hindi": "Rajnigandha",
        "display_english": "Rajnigandha",
        "category": "tobacco",
        "brand_owner": "DS Group",
    },
    "pan_parag": {
        "display_tamil": "Pan Parag",
        "display_hindi": "Pan Parag",
        "display_english": "Pan Parag",
        "category": "tobacco",
        "brand_owner": "Pan Parag",
    },
    "pan_masala": {
        "display_tamil": "Paan masala",
        "display_hindi": "Paan masala",
        "display_english": "Pan Masala",
        "category": "tobacco",
        "brand_owner": None,
    },
    "gutka": {
        "display_tamil": "Gutka",
        "display_hindi": "Gutka",
        "display_english": "Gutka",
        "category": "tobacco",
        "brand_owner": None,
    },
    "gold_flake": {
        "display_tamil": "Gold Flake cigarette",
        "display_hindi": "Gold Flake cigarette",
        "display_english": "Gold Flake",
        "category": "tobacco",
        "brand_owner": "ITC",
    },
    "classic_cigarette": {
        "display_tamil": "Classic cigarette",
        "display_hindi": "Classic cigarette",
        "display_english": "ITC Classic",
        "category": "tobacco",
        "brand_owner": "ITC",
    },
    "navy_cut": {
        "display_tamil": "Navy Cut cigarette",
        "display_hindi": "Navy Cut cigarette",
        "display_english": "Wills Navy Cut",
        "category": "tobacco",
        "brand_owner": "ITC",
    },
    "wills_cigarette": {
        "display_tamil": "Wills cigarette",
        "display_hindi": "Wills cigarette",
        "display_english": "Wills Cigarette",
        "category": "tobacco",
        "brand_owner": "ITC",
    },
    "bidi": {
        "display_tamil": "Beedi",
        "display_hindi": "Bidi",
        "display_english": "Bidi",
        "category": "tobacco",
        "brand_owner": None,
    },

    # ── Vegetables ──
    "apple": {
        "display_tamil": "Apple",
        "display_hindi": "Seb",
        "display_english": "Apple",
        "category": "fruits",
        "brand_owner": None,
    },
    "onion": {
        "display_tamil": "Vengayam",
        "display_hindi": "Pyaaz",
        "display_english": "Onion",
        "category": "vegetables",
        "brand_owner": None,
    },
    "potato": {
        "display_tamil": "Urulaikizhangu",
        "display_hindi": "Aloo",
        "display_english": "Potato",
        "category": "vegetables",
        "brand_owner": None,
    },
    "tomato": {
        "display_tamil": "Thakkali",
        "display_hindi": "Tamatar",
        "display_english": "Tomato",
        "category": "vegetables",
        "brand_owner": None,
    },
}


# ═══════════════════════════════════════════════════════════════════════
# ITEM_MAPPINGS: local language variants → canonical item_id
# (unchanged from previous version)
# ═══════════════════════════════════════════════════════════════════════

ITEM_MAPPINGS = {
    # ═══════════════════════════════════════════
    # GRAINS & FLOUR
    # ═══════════════════════════════════════════
    "maavu": "wheat_flour", "maav": "wheat_flour", "aata": "wheat_flour",
    "atta": "wheat_flour", "wheat flour": "wheat_flour", "wheat": "wheat_flour",
    "godhumai maavu": "wheat_flour", "gehun": "wheat_flour", "godhumai": "wheat_flour",
    "aashirvaad": "aashirvaad_atta", "ashirvaad": "aashirvaad_atta",
    "aashirvad": "aashirvaad_atta", "aashirvaad atta": "aashirvaad_atta",
    "aashirvaad aata": "aashirvaad_atta",
    "pillsbury": "pillsbury_atta", "pillsbury atta": "pillsbury_atta",
    "pilsbury": "pillsbury_atta",
    "annapurna atta": "annapurna_atta", "annapurna aata": "annapurna_atta",
    "nature fresh": "nature_fresh_atta", "nature fresh atta": "nature_fresh_atta",
    "fortune atta": "fortune_atta", "fortune aata": "fortune_atta",
    "rajdhani": "rajdhani_atta", "rajdhani atta": "rajdhani_atta",
    "rajdhani aata": "rajdhani_atta",
    "shakti bhog": "shakti_bhog_atta", "shakti bhog atta": "shakti_bhog_atta",
    "shaktibhog": "shakti_bhog_atta",
    "rice": "rice", "arisi": "rice", "chawal": "rice", "chaval": "rice",
    "basmati": "rice", "ponni rice": "rice", "ponni": "rice",
    "sona masoori": "rice", "sona masuri": "rice",
    "india gate": "india_gate_rice", "india gate basmati": "india_gate_rice",
    "daawat": "daawat_rice", "dawat": "daawat_rice", "daawat basmati": "daawat_rice",
    "rice flour": "rice_flour", "idiyappam maavu": "rice_flour",
    "rava": "rava", "sooji": "rava", "suji": "rava", "semolina": "rava",
    "maida": "maida", "refined flour": "maida",
    "ragi flour": "ragi_flour", "ragi maavu": "ragi_flour", "ragi": "ragi_flour",
    "poha": "poha", "aval": "poha", "flattened rice": "poha",
    "broken wheat": "broken_wheat", "dalia": "broken_wheat",
    "godhuma rava": "broken_wheat", "daliya": "broken_wheat",

    # ═══════════════════════════════════════════
    # PULSES
    # ═══════════════════════════════════════════
    "toor dal": "toor_dal", "thuvaram paruppu": "toor_dal",
    "arhar dal": "toor_dal", "arhar": "toor_dal",
    "paruppu": "toor_dal", "dal": "toor_dal", "daal": "toor_dal",
    "urad dal": "urad_dal", "ulundu paruppu": "urad_dal",
    "ulundu": "urad_dal", "urad": "urad_dal",
    "moong dal": "moong_dal", "payatham paruppu": "moong_dal", "moong": "moong_dal",
    "chana dal": "chana_dal", "kadalai paruppu": "chana_dal", "chana": "chana_dal",
    "masoor dal": "masoor_dal", "masoor": "masoor_dal",
    "rajma": "rajma", "kidney beans": "rajma",
    "chickpea": "chickpea", "chole": "chickpea", "chhole": "chickpea",
    "kondakadalai": "chickpea", "kabuli chana": "chickpea",
    "tata sampann dal": "tata_sampann_dal", "tata sampann": "tata_sampann_dal",

    # ═══════════════════════════════════════════
    # OIL
    # ═══════════════════════════════════════════
    "sunflower oil": "sunflower_oil", "sunflower": "sunflower_oil",
    "sooriyan ennai": "sunflower_oil", "surajmukhi tel": "sunflower_oil",
    "palm oil": "palm_oil", "panai ennai": "palm_oil",
    "ennai": "sunflower_oil", "oil": "sunflower_oil", "tel": "sunflower_oil",
    "groundnut oil": "groundnut_oil", "nilakadalai ennai": "groundnut_oil",
    "mungfali tel": "groundnut_oil",
    "coconut oil": "coconut_oil", "thengai ennai": "coconut_oil",
    "nariyal tel": "coconut_oil",
    "mustard oil": "mustard_oil", "kadugu ennai": "mustard_oil",
    "sarson ka tel": "mustard_oil", "sarson tel": "mustard_oil",
    "sesame oil": "sesame_oil", "nallennai": "sesame_oil",
    "gingelly oil": "sesame_oil", "til ka tel": "sesame_oil",
    "fortune": "fortune_oil", "fortune oil": "fortune_oil",
    "fortune sunflower": "fortune_oil",
    "saffola": "saffola_oil", "saffola oil": "saffola_oil",
    "saffola gold": "saffola_oil",
    "sundrop": "sundrop_oil", "sundrop oil": "sundrop_oil",
    "dhara": "dhara_oil", "dhara oil": "dhara_oil",
    "gemini": "gemini_oil", "gemini oil": "gemini_oil",
    "goldwinner": "goldwinner_oil", "gold winner": "goldwinner_oil",
    "goldwinner oil": "goldwinner_oil", "gold winner oil": "goldwinner_oil",
    "idhayam": "idhayam_oil", "idhayam oil": "idhayam_oil",
    "idhayam gingelly": "idhayam_oil",
    "kaleesuwari": "kaleesuwari_oil", "kaleesuwari oil": "kaleesuwari_oil",
    "dalda": "dalda", "dalda vanaspati": "dalda",
    "rath": "rath_oil", "rath oil": "rath_oil",
    "postman": "postman_oil", "postman oil": "postman_oil",

    # ═══════════════════════════════════════════
    # SUGAR, SALT & CONDIMENTS
    # ═══════════════════════════════════════════
    "sugar": "sugar", "sakkarai": "sugar", "cheeni": "sugar",
    "chini": "sugar", "shakkar": "sugar",
    "jaggery": "jaggery", "vellam": "jaggery", "gur": "jaggery", "gud": "jaggery",
    "salt": "salt", "uppu": "salt", "namak": "salt", "iodised salt": "salt",
    "tata salt": "tata_salt", "tata namak": "tata_salt",
    "captain cook": "captain_cook_salt", "captain cook salt": "captain_cook_salt",
    "annapurna salt": "annapurna_salt", "annapurna namak": "annapurna_salt",
    "kissan": "kissan_ketchup", "kissan ketchup": "kissan_ketchup",
    "kissan jam": "kissan_ketchup", "kissan sauce": "kissan_ketchup",
    "maggi sauce": "maggi_sauce", "maggi ketchup": "maggi_sauce",
    "maggi hot sweet": "maggi_sauce",
    "tops": "tops_sauce", "tops ketchup": "tops_sauce",
    "cremica": "cremica_sauce", "cremica ketchup": "cremica_sauce",
    "chings": "ching_sauce", "chings sauce": "ching_sauce",
    "ching's": "ching_sauce",

    # ═══════════════════════════════════════════
    # BISCUITS
    # ═══════════════════════════════════════════
    "parle g": "parle_g_biscuit", "parle-g": "parle_g_biscuit",
    "parle": "parle_g_biscuit", "parleg": "parle_g_biscuit",
    "parle ji": "parle_g_biscuit", "parle glucose": "parle_g_biscuit",
    "monaco": "parle_monaco", "parle monaco": "parle_monaco",
    "krackjack": "parle_krackjack", "parle krackjack": "parle_krackjack",
    "crack jack": "parle_krackjack", "krakjack": "parle_krackjack",
    "hide and seek": "parle_hide_seek", "hide & seek": "parle_hide_seek",
    "hide n seek": "parle_hide_seek", "parle hide seek": "parle_hide_seek",
    "20-20": "parle_20_20", "parle 20 20": "parle_20_20",
    "parle 20-20": "parle_20_20", "twenty twenty": "parle_20_20",
    "marie": "marie_biscuit", "marie gold": "marie_biscuit",
    "marie biscuit": "marie_biscuit", "britannia marie": "marie_biscuit",
    "good day": "britannia_good_day", "britannia good day": "britannia_good_day",
    "goodday": "britannia_good_day",
    "50-50": "britannia_50_50", "fifty fifty": "britannia_50_50",
    "britannia 50 50": "britannia_50_50", "50 50": "britannia_50_50",
    "tiger biscuit": "britannia_tiger", "britannia tiger": "britannia_tiger",
    "tiger": "britannia_tiger",
    "milk bikis": "britannia_milk_bikis", "milkbikis": "britannia_milk_bikis",
    "britannia milk bikis": "britannia_milk_bikis",
    "bourbon": "britannia_bourbon", "bourbon biscuit": "britannia_bourbon",
    "britannia bourbon": "britannia_bourbon",
    "nutrichoice": "britannia_nutrichoice", "nutri choice": "britannia_nutrichoice",
    "britannia nutrichoice": "britannia_nutrichoice",
    "digestive biscuit": "britannia_digestive", "digestive": "britannia_digestive",
    "britannia digestive": "britannia_digestive",
    "sunfeast": "sunfeast_biscuit", "sun feast": "sunfeast_biscuit",
    "sunfeast biscuit": "sunfeast_biscuit",
    "dark fantasy": "sunfeast_dark_fantasy", "sunfeast dark fantasy": "sunfeast_dark_fantasy",
    "mom magic": "sunfeast_mom_magic", "sunfeast mom magic": "sunfeast_mom_magic",
    "priyagold": "priyagold_biscuit", "priya gold": "priyagold_biscuit",
    "priyagold biscuit": "priyagold_biscuit",
    "oreo": "oreo", "oreo biscuit": "oreo",
    "biscuit": "biscuit", "biscit": "biscuit", "biscut": "biscuit",

    # ═══════════════════════════════════════════
    # CHIPS & NAMKEEN
    # ═══════════════════════════════════════════
    "lays": "lays_chips", "lay's": "lays_chips", "lays chips": "lays_chips",
    "kurkure": "kurkure", "kurkuray": "kurkure",
    "bingo": "bingo_chips", "bingo chips": "bingo_chips",
    "bingo mad angles": "bingo_chips",
    "uncle chipps": "uncle_chipps", "uncle chips": "uncle_chipps",
    "haldiram": "haldiram", "haldirams": "haldiram",
    "haldiram's": "haldiram", "haldiram namkeen": "haldiram",
    "bikaji": "bikaji", "bikaji namkeen": "bikaji",
    "chips": "chips", "mixture": "mixture", "murukku": "murukku",

    # ═══════════════════════════════════════════
    # NOODLES & READY TO EAT
    # ═══════════════════════════════════════════
    "maggi": "maggi", "maggy": "maggi", "magi": "maggi",
    "noodles": "maggi", "instant noodles": "maggi",
    "maggi masala": "maggi_masala", "maggi 2 minute": "maggi",
    "maggi noodles": "maggi",
    "yippee": "yippee_noodles", "yipee": "yippee_noodles",
    "yippee noodles": "yippee_noodles", "sunfeast yippee": "yippee_noodles",
    "top ramen": "top_ramen", "topramen": "top_ramen",
    "wai wai": "wai_wai", "waiwai": "wai_wai",
    "chings noodles": "ching_noodles",
    "knorr": "knorr_soup", "knorr soup": "knorr_soup",
    "mtr": "mtr_ready_mix", "mtr mix": "mtr_ready_mix",
    "mtr ready mix": "mtr_ready_mix",
    "gits": "gits_mix", "gits mix": "gits_mix",
    "itc kitchens": "itc_kitchens", "kitchens of india": "itc_kitchens",

    # ═══════════════════════════════════════════
    # SOAPS
    # ═══════════════════════════════════════════
    "soap": "bath_soap", "sabun": "bath_soap", "bath soap": "bath_soap",
    "lux": "lux_soap", "lux soap": "lux_soap",
    "lifebuoy": "lifebuoy_soap", "lifebuoy soap": "lifebuoy_soap",
    "life buoy": "lifebuoy_soap",
    "dove": "dove_soap", "dove soap": "dove_soap",
    "pears": "pears_soap", "pears soap": "pears_soap",
    "hamam": "hamam_soap", "hamam soap": "hamam_soap",
    "santoor": "santoor_soap", "santoor soap": "santoor_soap",
    "cinthol": "cinthol_soap", "cinthol soap": "cinthol_soap",
    "godrej no 1": "godrej_no1_soap", "godrej no1": "godrej_no1_soap",
    "godrej soap": "godrej_no1_soap",
    "dettol soap": "dettol_soap", "dettol bath": "dettol_soap",
    "savlon soap": "savlon_soap", "savlon": "savlon_soap",
    "nirma soap": "nirma_soap", "nirma bath": "nirma_soap",
    "medimix": "medimix_soap", "medimix soap": "medimix_soap",
    "mysore sandal": "mysore_sandal_soap", "mysore sandal soap": "mysore_sandal_soap",
    "margo": "margo_soap", "margo soap": "margo_soap", "margo neem": "margo_soap",

    # ═══════════════════════════════════════════
    # DETERGENT & CLEANING
    # ═══════════════════════════════════════════
    "detergent": "detergent", "washing powder": "detergent",
    "surf": "surf_excel_detergent", "surf excel": "surf_excel_detergent",
    "surf ekcel": "surf_excel_detergent", "sarf": "surf_excel_detergent",
    "sarf excel": "surf_excel_detergent", "surf exel": "surf_excel_detergent",
    "ariel": "ariel_detergent", "ariel detergent": "ariel_detergent",
    "ariel powder": "ariel_detergent",
    "tide": "tide_detergent", "tide powder": "tide_detergent",
    "tide detergent": "tide_detergent",
    "rin": "rin_detergent", "rin powder": "rin_detergent",
    "rin bar": "rin_detergent", "rin detergent": "rin_detergent",
    "wheel": "wheel_detergent", "wheel powder": "wheel_detergent",
    "wheel detergent": "wheel_detergent",
    "nirma": "nirma_detergent", "nirma powder": "nirma_detergent",
    "nirma detergent": "nirma_detergent",
    "ghadi": "ghadi_detergent", "ghadi detergent": "ghadi_detergent",
    "ghadi powder": "ghadi_detergent",
    "henko": "henko_detergent", "henko stain champion": "henko_detergent",
    "vim": "vim_dish", "vim bar": "vim_dish", "vim liquid": "vim_dish",
    "vim gel": "vim_dish",
    "pril": "pril_dish", "pril liquid": "pril_dish",
    "colin": "colin_cleaner", "colin glass": "colin_cleaner",
    "harpic": "harpic", "harpic toilet": "harpic",
    "lizol": "lizol", "lizol floor": "lizol",

    # ═══════════════════════════════════════════
    # SHAMPOO & PERSONAL CARE
    # ═══════════════════════════════════════════
    "shampoo": "shampoo",
    "sunsilk": "sunsilk_shampoo", "sunsilk shampoo": "sunsilk_shampoo",
    "clinic plus": "clinic_plus_shampoo", "clinic": "clinic_plus_shampoo",
    "clinic plus shampoo": "clinic_plus_shampoo",
    "dove shampoo": "dove_shampoo",
    "head and shoulders": "head_shoulders", "head & shoulders": "head_shoulders",
    "head shoulders": "head_shoulders",
    "pantene": "pantene_shampoo", "pantene shampoo": "pantene_shampoo",
    "tresemme": "tresemme_shampoo",
    "meera": "meera_shampoo", "meera shampoo": "meera_shampoo",
    "chik": "chik_shampoo", "chik shampoo": "chik_shampoo",
    "toothpaste": "toothpaste", "paste": "toothpaste", "tooth paste": "toothpaste",
    "colgate": "colgate", "colgate paste": "colgate",
    "pepsodent": "pepsodent", "pepsodent paste": "pepsodent",
    "closeup": "closeup", "close up": "closeup", "close-up": "closeup",
    "dabur red": "dabur_red", "dabur red paste": "dabur_red",
    "fair and lovely": "fair_lovely", "fair & lovely": "fair_lovely",
    "glow and lovely": "fair_lovely", "glow & lovely": "fair_lovely",
    "vaseline": "vaseline", "vaseline cream": "vaseline",
    "navratna": "navratna_oil", "navratna tel": "navratna_oil",
    "navratna oil": "navratna_oil",
    "parachute": "parachute_hair_oil", "parachute oil": "parachute_hair_oil",
    "parachute coconut": "parachute_hair_oil",
    "johnson": "johnsons_baby", "johnson's": "johnsons_baby",
    "johnson baby": "johnsons_baby", "johnsons": "johnsons_baby",

    # ═══════════════════════════════════════════
    # DAIRY
    # ═══════════════════════════════════════════
    "milk": "milk", "paal": "milk", "doodh": "milk", "dudh": "milk",
    "curd": "curd", "thayir": "curd", "dahi": "curd",
    "butter": "butter", "vennai": "butter", "makhan": "butter",
    "ghee": "ghee", "nei": "ghee", "desi ghee": "ghee",
    "paneer": "paneer",
    "amul butter": "amul_butter", "amul makkhan": "amul_butter",
    "amul ghee": "amul_ghee",
    "amul milk": "amul_milk", "amul taaza": "amul_milk", "amul gold": "amul_milk",
    "amul cheese": "amul_cheese", "amul cheese slice": "amul_cheese",
    "amul paneer": "amul_paneer",
    "amul curd": "amul_curd", "amul dahi": "amul_curd",
    "amul lassi": "amul_lassi",
    "amul ice cream": "amul_ice_cream",
    "nandini": "nandini_milk", "nandini milk": "nandini_milk",
    "nandini paal": "nandini_milk",
    "aavin": "aavin_milk", "aavin milk": "aavin_milk", "aavin paal": "aavin_milk",
    "milma": "milma_milk", "milma milk": "milma_milk",
    "vijaya": "vijaya_milk", "vijaya milk": "vijaya_milk",
    "vijaya paal": "vijaya_milk",
    "mother dairy": "mother_dairy", "mother dairy milk": "mother_dairy",
    "milkmaid": "nestle_milkmaid", "nestle milkmaid": "nestle_milkmaid",

    # ═══════════════════════════════════════════
    # SPICES & MASALA
    # ═══════════════════════════════════════════
    "turmeric": "turmeric", "haldi": "turmeric", "manjal": "turmeric",
    "chili powder": "chili_powder", "chilli powder": "chili_powder",
    "milagai podi": "chili_powder", "mirchi powder": "chili_powder",
    "lal mirch": "chili_powder", "mirchi": "chili_powder",
    "pepper": "pepper", "milagu": "pepper", "kali mirch": "pepper",
    "cumin": "cumin", "jeeragam": "cumin", "jeera": "cumin", "zeera": "cumin",
    "coriander powder": "coriander_powder", "dhaniya powder": "coriander_powder",
    "malli podi": "coriander_powder", "dhaniya": "coriander_powder",
    "garam masala": "garam_masala", "masala": "garam_masala",
    "mustard seeds": "mustard_seeds", "kadugu": "mustard_seeds", "rai": "mustard_seeds",
    "mdh": "mdh_masala", "mdh masala": "mdh_masala",
    "mdh chana masala": "mdh_masala", "mdh deggi mirch": "mdh_masala",
    "everest": "everest_masala", "everest masala": "everest_masala",
    "everest tikhalal": "everest_masala",
    "catch": "catch_masala", "catch masala": "catch_masala",
    "catch sprinkler": "catch_masala",
    "tata sampann masala": "tata_sampann_masala",
    "sakthi": "sakthi_masala", "sakthi masala": "sakthi_masala",
    "sakthi podi": "sakthi_masala",
    "eastern": "eastern_masala", "eastern masala": "eastern_masala",
    "eastern curry": "eastern_masala",
    "aachi": "aachi_masala", "aachi masala": "aachi_masala",
    "aachi podi": "aachi_masala",
    "777": "triple_seven_masala", "777 masala": "triple_seven_masala",
    "triple seven": "triple_seven_masala",
    "priya masala": "priya_masala", "priya pickle": "priya_masala",
    "sunrise masala": "sunrise_masala",

    # ═══════════════════════════════════════════
    # BEVERAGES (Tea / Coffee / Health drinks)
    # ═══════════════════════════════════════════
    "tea": "tea", "tea powder": "tea", "theneer": "tea",
    "chai": "tea", "chai patti": "tea",
    "tata tea": "tata_tea", "tata tea gold": "tata_tea",
    "tata tea premium": "tata_tea",
    "red label": "red_label_tea", "red label tea": "red_label_tea",
    "brooke bond red label": "red_label_tea",
    "taj mahal tea": "taj_mahal_tea", "taj mahal": "taj_mahal_tea",
    "brooke bond": "brooke_bond_tea", "brooke bond tea": "brooke_bond_tea",
    "3 roses": "brooke_bond_tea", "three roses": "brooke_bond_tea",
    "wagh bakri": "wagh_bakri_tea", "waghbakri": "wagh_bakri_tea",
    "society tea": "society_tea",
    "coffee": "coffee", "coffee powder": "coffee", "kaapi": "coffee",
    "filter coffee": "coffee",
    "bru": "bru_coffee", "bru coffee": "bru_coffee", "bru instant": "bru_coffee",
    "nescafe": "nescafe", "nescafe coffee": "nescafe", "nescafe classic": "nescafe",
    "sunrise coffee": "sunrise_coffee", "sunrise": "sunrise_coffee",
    "cothas": "cothas_coffee", "cothas coffee": "cothas_coffee",
    "narasus": "narasus_coffee", "narasu's": "narasus_coffee",
    "narasus coffee": "narasus_coffee",
    "leo coffee": "leo_coffee", "leo": "leo_coffee",
    "horlicks": "horlicks", "horlicks powder": "horlicks",
    "boost": "boost", "boost powder": "boost",
    "bournvita": "bournvita", "bournvita powder": "bournvita",
    "complan": "complan", "complan powder": "complan",
    "glucon d": "glucon_d", "glucon-d": "glucon_d", "glucose": "glucon_d",
    "glucond": "glucon_d",
    "milo": "milo",

    # ═══════════════════════════════════════════
    # COLD DRINKS & WATER
    # ═══════════════════════════════════════════
    "coca cola": "coca_cola", "coke": "coca_cola", "coca-cola": "coca_cola",
    "cola": "coca_cola",
    "pepsi": "pepsi",
    "sprite": "sprite",
    "limca": "limca",
    "thums up": "thums_up", "thumbs up": "thums_up", "thumps up": "thums_up",
    "fanta": "fanta",
    "maaza": "maaza", "maza": "maaza",
    "frooti": "frooti", "fruiti": "frooti",
    "slice": "slice", "slice mango": "slice",
    "real juice": "real_juice", "real": "real_juice",
    "b natural": "b_natural",
    "mountain dew": "mountain_dew", "dew": "mountain_dew",
    "7 up": "seven_up", "7up": "seven_up", "seven up": "seven_up",
    "appy fizz": "appy_fizz", "appy": "appy_fizz",
    "bisleri": "bisleri", "bisleri water": "bisleri",
    "kinley": "kinley", "kinley water": "kinley",
    "aquafina": "aquafina", "aquafina water": "aquafina",
    "bailley": "bailley", "bailey": "bailley",

    # ═══════════════════════════════════════════
    # CHOCOLATE & CONFECTIONERY
    # ═══════════════════════════════════════════
    "dairy milk": "dairy_milk", "cadbury": "dairy_milk",
    "cadbury dairy milk": "dairy_milk", "dairymilk": "dairy_milk",
    "kitkat": "kitkat", "kit kat": "kitkat", "kit-kat": "kitkat",
    "munch": "munch", "nestle munch": "munch",
    "five star": "five_star", "5 star": "five_star", "fivestar": "five_star",
    "perk": "perk", "cadbury perk": "perk",
    "gems": "gems", "cadbury gems": "gems",
    "melody": "melody", "parle melody": "melody",
    "eclairs": "eclairs", "cadbury eclairs": "eclairs",

    # ═══════════════════════════════════════════
    # BABY & HEALTH
    # ═══════════════════════════════════════════
    "cerelac": "cerelac", "nestle cerelac": "cerelac",
    "farex": "farex",
    "nestum": "nestum", "nestle nestum": "nestum",
    "dettol": "dettol_antiseptic", "dettol liquid": "dettol_antiseptic",
    "dettol antiseptic": "dettol_antiseptic",
    "johnson baby powder": "johnsons_baby_powder",
    "johnson's baby powder": "johnsons_baby_powder",

    # ═══════════════════════════════════════════
    # TOBACCO
    # ═══════════════════════════════════════════
    "vimal": "vimal_pan_masala", "vimal pan masala": "vimal_pan_masala",
    "rajnigandha": "rajnigandha", "rajni gandha": "rajnigandha",
    "pan parag": "pan_parag", "panparag": "pan_parag",
    "pan masala": "pan_masala", "paan masala": "pan_masala",
    "gutka": "gutka", "gutkha": "gutka",
    "gold flake": "gold_flake", "goldflake": "gold_flake",
    "gold flake kings": "gold_flake",
    "classic milds": "classic_cigarette", "classic cigarette": "classic_cigarette",
    "classic": "classic_cigarette",
    "navy cut": "navy_cut", "navycut": "navy_cut",
    "wills": "wills_cigarette", "wills navy cut": "wills_cigarette",
    "bidi": "bidi", "beedi": "bidi",
    "cigarette": "classic_cigarette", "sigret": "classic_cigarette",

    # ═══════════════════════════════════════════
    # VEGETABLES
    # ═══════════════════════════════════════════
    "apple": "apple", "apples": "apple", "seb": "apple", "sebs": "apple",
    "onion": "onion", "vengayam": "onion", "pyaaz": "onion",
    "pyaz": "onion", "ulli": "onion",
    "potato": "potato", "urulai": "potato", "aloo": "potato", "aaloo": "potato",
    "tomato": "tomato", "thakkali": "tomato", "tamatar": "tomato",

    # ═══════════════════════════════════════════
    # TELUGU VARIANTS
    # ═══════════════════════════════════════════
    # Grains
    "biyyam": "rice", "godhumalu": "wheat_flour", "godhuma pindi": "wheat_flour",
    "pindi": "wheat_flour", "bombai rava": "rava", "rawa": "rava",
    "atukulu": "poha",
    # Pulses
    "pappu": "toor_dal", "kandi pappu": "toor_dal", "minapa pappu": "urad_dal",
    "pesara pappu": "moong_dal", "senaga pappu": "chana_dal",
    "senagalu": "chickpea", "rajma": "rajma",
    # Oil
    "nune": "sunflower_oil", "nuvvula nune": "sesame_oil",
    "kobbari nune": "coconut_oil", "aavala nune": "mustard_oil",
    "verusenaga nune": "groundnut_oil",
    # Sugar & salt
    "chakera": "sugar", "bellam": "jaggery", "uppu": "salt",
    # Vegetables
    "ullipaya": "onion", "bangaladumpa": "potato", "tomato": "tomato",
    # Spices
    "pasupu": "turmeric", "mirapa kayalu": "chili_powder",
    "mirchi": "chili_powder", "jeelakarra": "cumin",
    "dhaniyalu": "coriander_powder", "avalu": "mustard_seeds",
    # Dairy
    "palu": "milk", "perugu": "curd", "venna": "butter", "neyyi": "ghee",
    # Beverages
    "kaafee": "coffee", "tee": "tea",
    # Common items
    "sabbu": "bath_soap", "shampoo": "shampoo",

    # ═══════════════════════════════════════════
    # TAMIL SCRIPT VARIANTS (from Sarvam STT or native-script input)
    # ═══════════════════════════════════════════
    "அரிசி": "rice", "கோதுமை மாவு": "wheat_flour", "கோதுமை": "wheat_flour",
    "ரவை": "rava", "மைதா": "maida", "ராகி மாவு": "ragi_flour",
    "அவல்": "poha", "அரிசி மாவு": "rice_flour",
    "துவரம் பருப்பு": "toor_dal", "துவரை": "toor_dal",
    "உளுந்தம் பருப்பு": "urad_dal", "உளுந்து": "urad_dal",
    "பயத்தம் பருப்பு": "moong_dal", "பயறு": "moong_dal",
    "கடலை பருப்பு": "chana_dal",
    "கொண்டைக்கடலை": "chickpea",
    "சர்க்கரை": "sugar", "வெல்லம்": "jaggery", "உப்பு": "salt",
    "எண்ணெய்": "sunflower_oil", "சூரியகாந்தி எண்ணெய்": "sunflower_oil",
    "தேங்காய் எண்ணெய்": "coconut_oil", "நல்லெண்ணெய்": "sesame_oil",
    "நிலக்கடலை எண்ணெய்": "groundnut_oil", "கடுகு எண்ணெய்": "mustard_oil",
    "பால்": "milk", "தயிர்": "curd", "வெண்ணெய்": "butter",
    "நெய்": "ghee", "பன்னீர்": "paneer",
    "வெங்காயம்": "onion", "உருளைக்கிழங்கு": "potato",
    "தக்காளி": "tomato", "ஆப்பிள்": "apple", "சேப்": "apple", "சேப்பிள்": "apple",
    "மஞ்சள்": "turmeric", "மிளகாய் பொடி": "chili_powder",
    "மிளகு": "pepper", "சீரகம்": "cumin", "கடுகு": "mustard_seeds",
    "மல்லி பொடி": "coriander_powder",
    "தேயிலை": "tea", "தேநீர்": "tea", "காபி": "coffee",
    "குளியல் சோப்பு": "bath_soap", "சோப்பு": "bath_soap",
    "வாஷிங் பவுடர்": "detergent", "பல் பேஸ்ட்": "toothpaste",
    "பிஸ்கட்": "biscuit", "சிப்ஸ்": "chips",

    # ═══════════════════════════════════════════
    # HINDI DEVANAGARI SCRIPT VARIANTS
    # ═══════════════════════════════════════════
    # Grains & flour
    "चावल": "rice", "गेहूं का आटा": "wheat_flour", "आटा": "wheat_flour",
    "गेहूं": "wheat_flour", "रवा": "rava", "सूजी": "rava",
    "मैदा": "maida", "रागी आटा": "ragi_flour", "पोहा": "poha",
    "चावल का आटा": "rice_flour", "दलिया": "broken_wheat",
    # Pulses
    "अरहर दाल": "toor_dal", "तूर दाल": "toor_dal",
    "उड़द दाल": "urad_dal", "मूंग दाल": "moong_dal",
    "चना दाल": "chana_dal", "मसूर दाल": "masoor_dal",
    "राजमा": "rajma", "छोले": "chickpea", "चना": "chickpea",
    # Sugar, salt, jaggery
    "चीनी": "sugar", "शक्कर": "sugar", "गुड़": "jaggery",
    "नमक": "salt",
    # Oil
    "तेल": "sunflower_oil", "सूरजमुखी तेल": "sunflower_oil",
    "नारियल तेल": "coconut_oil", "मूंगफली तेल": "groundnut_oil",
    "सरसों तेल": "mustard_oil", "सरसों का तेल": "mustard_oil",
    "तिल तेल": "sesame_oil", "तिल का तेल": "sesame_oil",
    # Dairy
    "दूध": "milk", "दही": "curd", "मक्खन": "butter",
    "घी": "ghee", "पनीर": "paneer",
    # Vegetables & fruits
    "प्याज": "onion", "आलू": "potato", "टमाटर": "tomato",
    "सेब": "apple", "केला": "banana", "अंगूर": "grapes",
    "संतरा": "orange", "नींबू": "lemon", "आम": "mango",
    # Spices
    "हल्दी": "turmeric", "लाल मिर्च": "chili_powder",
    "मिर्च पाउडर": "chili_powder", "काली मिर्च": "pepper",
    "जीरा": "cumin", "राई": "mustard_seeds", "सरसों": "mustard_seeds",
    "धनिया पाउडर": "coriander_powder", "गरम मसाला": "garam_masala",
    # Beverages
    "चाय": "tea", "चाय पत्ती": "tea", "कॉफी": "coffee",
    # Soap & household
    "साबुन": "bath_soap", "नहाने का साबुन": "bath_soap",
    "कपड़े धोने का साबुन": "detergent", "डिटर्जेंट": "detergent",
    "टूथपेस्ट": "toothpaste", "शैम्पू": "shampoo",
    # Snacks
    "बिस्कुट": "biscuit", "चिप्स": "chips", "नमकीन": "namkeen",
    # Eggs & meat
    "अंडा": "egg", "अंडे": "egg",
    "चिकन": "chicken", "मटन": "mutton",

    # ═══════════════════════════════════════════
    # TELUGU SCRIPT VARIANTS
    # ═══════════════════════════════════════════
    # Grains & flour
    "బియ్యం": "rice", "గోధుమ పిండి": "wheat_flour", "గోధుమ": "wheat_flour",
    "రవ్వ": "rava", "మైదా": "maida", "అటుకులు": "poha",
    "బియ్యం పిండి": "rice_flour",
    # Pulses
    "కందిపప్పు": "toor_dal", "మినుములు": "urad_dal", "పెసరపప్పు": "moong_dal",
    "శనగపప్పు": "chana_dal", "మసూర్ పప్పు": "masoor_dal",
    "సెనగలు": "chickpea",
    # Sugar, salt, jaggery
    "చక్కెర": "sugar", "పంచదార": "sugar", "బెల్లం": "jaggery", "ఉప్పు": "salt",
    # Oil
    "నూనె": "sunflower_oil", "కొబ్బరి నూనె": "coconut_oil",
    "వేరుశెనగ నూనె": "groundnut_oil", "ఆవ నూనె": "mustard_oil",
    "నువ్వుల నూనె": "sesame_oil",
    # Dairy
    "పాలు": "milk", "పెరుగు": "curd", "వెన్న": "butter", "నెయ్యి": "ghee",
    # Vegetables & fruits
    "ఉల్లిపాయ": "onion", "బంగాళాదుంప": "potato", "టమాట": "tomato",
    "ఆపిల్": "apple", "అరటి": "banana",
    # Spices
    "పసుపు": "turmeric", "కారం": "chili_powder", "మిరియాలు": "pepper",
    "జీలకర్ర": "cumin", "ఆవాలు": "mustard_seeds", "ధనియాల పొడి": "coriander_powder",
    # Beverages
    "టీ": "tea", "కాఫీ": "coffee",
    # Soap & household
    "సబ్బు": "bath_soap",
    # Snacks
    "బిస్కెట్": "biscuit",

    # ═══════════════════════════════════════════
    # KANNADA SCRIPT VARIANTS
    # ═══════════════════════════════════════════
    # Grains & flour
    "ಅಕ್ಕಿ": "rice", "ಗೋಧಿ ಹಿಟ್ಟು": "wheat_flour", "ಗೋಧಿ": "wheat_flour",
    "ರವೆ": "rava", "ಮೈದಾ": "maida", "ಅವಲಕ್ಕಿ": "poha",
    "ಅಕ್ಕಿ ಹಿಟ್ಟು": "rice_flour", "ರಾಗಿ ಹಿಟ್ಟು": "ragi_flour",
    # Pulses
    "ತೊಗರಿ ಬೇಳೆ": "toor_dal", "ಹೆಸರು ಬೇಳೆ": "moong_dal",
    "ಉದ್ದಿನ ಬೇಳೆ": "urad_dal", "ಕಡಲೆ ಬೇಳೆ": "chana_dal",
    "ಕಡಲೆ": "chickpea",
    # Sugar, salt, jaggery
    "ಸಕ್ಕರೆ": "sugar", "ಬೆಲ್ಲ": "jaggery", "ಉಪ್ಪು": "salt",
    # Oil
    "ಎಣ್ಣೆ": "sunflower_oil", "ತೆಂಗಿನ ಎಣ್ಣೆ": "coconut_oil",
    "ಕಡಲೆಕಾಯಿ ಎಣ್ಣೆ": "groundnut_oil", "ಸಾಸಿವೆ ಎಣ್ಣೆ": "mustard_oil",
    # Dairy
    "ಹಾಲು": "milk", "ಮೊಸರು": "curd", "ಬೆಣ್ಣೆ": "butter", "ತುಪ್ಪ": "ghee",
    # Vegetables & fruits
    "ಈರುಳ್ಳಿ": "onion", "ಆಲೂಗೆಡ್ಡೆ": "potato", "ಟೊಮ್ಯಾಟೊ": "tomato",
    "ಸೇಬು": "apple", "ಬಾಳೆಹಣ್ಣು": "banana",
    # Spices
    "ಅರಿಶಿನ": "turmeric", "ಮೆಣಸಿನಕಾಯಿ ಪುಡಿ": "chili_powder",
    "ಮೆಣಸು": "pepper", "ಜೀರಿಗೆ": "cumin", "ಸಾಸಿವೆ": "mustard_seeds",
    # Beverages
    "ಚಹಾ": "tea", "ಕಾಫಿ": "coffee",
    # Soap & household
    "ಸಾಬೂನು": "bath_soap",

    # ═══════════════════════════════════════════
    # KANNADA ROMANISED VARIANTS
    # ═══════════════════════════════════════════
    # Grains
    "akki": "rice", "godhi": "wheat_flour", "godhi hittu": "wheat_flour",
    "akki hittu": "rice_flour", "avalakki": "poha", "rave": "rava",
    "ragi hittu": "ragi_flour",
    # Pulses
    "togari bele": "toor_dal", "hesaru bele": "moong_dal",
    "uddin bele": "urad_dal", "kadale bele": "chana_dal",
    "kadale": "chickpea",
    # Sugar, salt, jaggery
    "sakkare": "sugar", "bella": "jaggery", "uppu": "salt",
    # Oil
    "enne": "sunflower_oil", "tengina enne": "coconut_oil",
    "kadalekayi enne": "groundnut_oil", "sasive enne": "mustard_oil",
    # Vegetables
    "eerulli": "onion", "aloo gedde": "potato", "tamato": "tomato",
    # Dairy
    "haalu": "milk", "mosaru": "curd", "benne": "butter", "tuppa": "ghee",
    # Spices
    "arishina": "turmeric", "menasu": "pepper", "jirige": "cumin",
    "sasive": "mustard_seeds", "mensina kayi pudi": "chili_powder",
    # Beverages
    "chaha": "tea", "kaafi": "coffee",
    # Soap
    "sabuunu": "bath_soap", "sabunu": "bath_soap",
}

# Build sorted keys list (longest first for whole-word matching)
_SORTED_KEYS = sorted(ITEM_MAPPINGS.keys(), key=len, reverse=True)
# Separators between words in an item phrase. Keys contain only letters,
# combining marks, digits, spaces and ' & -, so those are never split.
_WORD_SPLIT = re.compile(r"[\s,.;:!?()/+*\"]+")

# Tamil script display names (native script — overrides Romanised display_tamil in ITEM_CATALOG)
_TAMIL_SCRIPT_DISPLAY: dict[str, str] = {
    # Grains & flour
    "wheat_flour": "கோதுமை மாவு",
    "aashirvaad_atta": "ஆசீர்வாத் ஆட்டா",
    "pillsbury_atta": "பில்ஸ்பரி ஆட்டா",
    "annapurna_atta": "அன்னபூர்ணா ஆட்டா",
    "nature_fresh_atta": "நேச்சர் ஃப்ரெஷ் ஆட்டா",
    "fortune_atta": "ஃபார்ச்சூன் ஆட்டா",
    "rajdhani_atta": "ராஜ்தானி ஆட்டா",
    "shakti_bhog_atta": "சக்தி போக் ஆட்டா",
    "rice": "அரிசி",
    "india_gate_rice": "இந்தியா கேட் அரிசி",
    "daawat_rice": "தாவத் அரிசி",
    "rice_flour": "அரிசி மாவு",
    "rava": "ரவை",
    "maida": "மைதா மாவு",
    "ragi_flour": "ராகி மாவு",
    "poha": "அவல்",
    "broken_wheat": "கோதுமை ரவை",
    # Pulses
    "toor_dal": "துவரம் பருப்பு",
    "urad_dal": "உளுந்தம் பருப்பு",
    "moong_dal": "பயத்தம் பருப்பு",
    "chana_dal": "கடலை பருப்பு",
    "masoor_dal": "மசூர் பருப்பு",
    "rajma": "ராஜ்மா",
    "chickpea": "கொண்டைக்கடலை",
    "tata_sampann_dal": "டாடா சம்பன் பருப்பு",
    # Oil
    "sunflower_oil": "சூரியகாந்தி எண்ணெய்",
    "coconut_oil": "தேங்காய் எண்ணெய்",
    "groundnut_oil": "நிலக்கடலை எண்ணெய்",
    "mustard_oil": "கடுகு எண்ணெய்",
    "sesame_oil": "நல்லெண்ணெய்",
    "palm_oil": "பனை எண்ணெய்",
    "fortune_oil": "ஃபார்ச்சூன் எண்ணெய்",
    "saffola_oil": "சஃபோலா எண்ணெய்",
    "sundrop_oil": "சன்டிராப் எண்ணெய்",
    "idhayam_oil": "இதயம் நல்லெண்ணெய்",
    "goldwinner_oil": "கோல்ட் வின்னர் எண்ணெய்",
    "kaleesuwari_oil": "களீஸ்வரி எண்ணெய்",
    # Sugar, salt & condiments
    "sugar": "சர்க்கரை",
    "jaggery": "வெல்லம்",
    "salt": "உப்பு",
    "tata_salt": "டாடா உப்பு",
    "captain_cook_salt": "கேப்டன் குக் உப்பு",
    "annapurna_salt": "அன்னபூர்ணா உப்பு",
    # Dairy
    "milk": "பால்",
    "curd": "தயிர்",
    "butter": "வெண்ணெய்",
    "ghee": "நெய்",
    "paneer": "பன்னீர்",
    "amul_butter": "அமுல் வெண்ணெய்",
    "amul_ghee": "அமுல் நெய்",
    "amul_milk": "அமுல் பால்",
    "amul_curd": "அமுல் தயிர்",
    "aavin_milk": "ஆவின் பால்",
    "nandini_milk": "நந்தினி பால்",
    # Vegetables & fruits
    "onion": "வெங்காயம்",
    "potato": "உருளைக்கிழங்கு",
    "tomato": "தக்காளி",
    "apple": "ஆப்பிள்",
    # Spices
    "turmeric": "மஞ்சள்",
    "chili_powder": "மிளகாய் பொடி",
    "pepper": "மிளகு",
    "cumin": "சீரகம்",
    "coriander_powder": "மல்லி பொடி",
    "garam_masala": "கரம் மசாலா",
    "mustard_seeds": "கடுகு",
    "sakthi_masala": "சக்தி மசாலா",
    "aachi_masala": "ஆச்சி மசாலா",
    # Biscuits
    "parle_g_biscuit": "பார்லே ஜி",
    "marie_biscuit": "மேரி பிஸ்கட்",
    "britannia_good_day": "குட் டே",
    "biscuit": "பிஸ்கட்",
    # Beverages
    "tea": "தேயிலை",
    "coffee": "காபி",
    "bru_coffee": "ப்ரூ காபி",
    "horlicks": "ஹார்லிக்ஸ்",
    "boost": "பூஸ்ட்",
    "bournvita": "போர்ன்விட்டா",
    # Personal care
    "bath_soap": "குளியல் சோப்பு",
    "detergent": "வாஷிங் பவுடர்",
    "shampoo": "ஷாம்பு",
    "toothpaste": "பல் பேஸ்ட்",
    # Snacks & others
    "chips": "சிப்ஸ்",
    "maggi": "மேகி நூடுல்ஸ்",
    "maggi_masala": "மேகி மசாலா நூடுல்ஸ்",
}

# Kannada display names (separate dict to avoid bloating ITEM_CATALOG entries)
_KANNADA_DISPLAY: dict[str, str] = {
    "wheat_flour": "ಗೋಧಿ ಹಿಟ್ಟು",
    "rice": "ಅಕ್ಕಿ",
    "rice_flour": "ಅಕ್ಕಿ ಹಿಟ್ಟು",
    "rava": "ರವೆ",
    "maida": "ಮೈದಾ",
    "ragi_flour": "ರಾಗಿ ಹಿಟ್ಟು",
    "poha": "ಅವಲಕ್ಕಿ",
    "broken_wheat": "ಗೋಧಿ ರವೆ",
    "toor_dal": "ತೊಗರಿ ಬೇಳೆ",
    "moong_dal": "ಹೆಸರು ಬೇಳೆ",
    "urad_dal": "ಉದ್ದಿನ ಬೇಳೆ",
    "chana_dal": "ಕಡಲೆ ಬೇಳೆ",
    "masoor_dal": "ಮಸೂರ ಬೇಳೆ",
    "rajma": "ರಾಜ್ಮಾ",
    "chickpea": "ಕಡಲೆ",
    "sunflower_oil": "ಸೂರ್ಯಕಾಂತಿ ಎಣ್ಣೆ",
    "coconut_oil": "ತೆಂಗಿನ ಎಣ್ಣೆ",
    "groundnut_oil": "ಕಡಲೆಕಾಯಿ ಎಣ್ಣೆ",
    "mustard_oil": "ಸಾಸಿವೆ ಎಣ್ಣೆ",
    "sesame_oil": "ಎಳ್ಳಿನ ಎಣ್ಣೆ",
    "sugar": "ಸಕ್ಕರೆ",
    "jaggery": "ಬೆಲ್ಲ",
    "salt": "ಉಪ್ಪು",
    "onion": "ಈರುಳ್ಳಿ",
    "potato": "ಆಲೂ ಗೆಡ್ಡೆ",
    "tomato": "ಟೊಮ್ಯಾಟೊ",
    "apple": "ಸೇಬು",
    "milk": "ಹಾಲು",
    "curd": "ಮೊಸರು",
    "butter": "ಬೆಣ್ಣೆ",
    "ghee": "ತುಪ್ಪ",
    "paneer": "ಪನೀರ್",
    "turmeric": "ಅರಿಶಿನ",
    "chili_powder": "ಮೆಣಸಿನ ಕಾಯಿ ಪುಡಿ",
    "pepper": "ಮೆಣಸು",
    "cumin": "ಜೀರಿಗೆ",
    "coriander_powder": "ಕೊತ್ತಂಬರಿ ಪುಡಿ",
    "garam_masala": "ಗರಮ್ ಮಸಾಲೆ",
    "mustard_seeds": "ಸಾಸಿವೆ",
    "tea": "ಚಹಾ",
    "coffee": "ಕಾಫಿ",
    "bath_soap": "ಸಾಬೂನು",
    "detergent": "ಬಟ್ಟೆ ತೊಳೆಯುವ ಪುಡಿ",
    "shampoo": "ಶಾಂಪೂ",
    "toothpaste": "ಹಲ್ಲಿನ ಪೇಸ್ಟ್",
    "biscuit": "ಬಿಸ್ಕೆಟ್",
    "chips": "ಚಿಪ್ಸ್",
    "maggi": "ಮ್ಯಾಗಿ",
}

# Threshold constants
CONFIDENT_SCORE = 80
CLARIFY_SCORE = 50


def _build_item_clarification(original_text: str, options: list[str]) -> dict:
    """Build a needs_clarification response.

    With `options` (1-3 candidates, the 50-79 confidence tier): asks the owner
    to confirm one of the suggested matches by number.

    With `options` empty (the <50 confidence "no match" tier, or a degenerate
    empty catalog): there is nothing worth suggesting, so this instead tells
    the owner the item wasn't recognized and asks them to resend it. Either
    way, no canonical_id is minted here — the caller must wait for a resolved
    clarification (see resolve_clarification) or a fresh, recognizable message
    before anything gets normalized or written to inventory_state.
    """
    stripped = original_text.strip()

    if not options:
        return {
            "needs_clarification": True,
            "original_text": stripped,
            "question_tamil": f"'{stripped}' எந்த பொருள்னு எனக்கு புரியல. தயவுசெய்து சரியான பொருள் பேரை மறுபடியும் அனுப்புங்க.",
            "question_hindi": f"'{stripped}' कौनसा आइटम है समझ नहीं आया। कृपया सही आइटम का नाम दोबारा भेजिए।",
            "question_telugu": f"'{stripped}' ఏ వస్తువో నాకు అర్థం కాలేదు. దయచేసి సరైన వస్తువు పేరును మళ్ళీ పంపండి.",
            "question_kannada": f"'{stripped}' ಯಾವ ವಸ್ತು ಅಂತ ನನಗೆ ಅರ್ಥ ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಸರಿಯಾದ ವಸ್ತುವಿನ ಹೆಸರನ್ನು ಮತ್ತೆ ಕಳಿಸಿ.",
            "question_english": f"I couldn't recognize '{stripped}' as an item. Please resend the correct item name.",
            "options": [],
        }

    options_text_tamil = "\n".join(
        f"{i}. {ITEM_CATALOG.get(o, {}).get('display_tamil', o)}"
        for i, o in enumerate(options, 1)
    )
    options_text_hindi = "\n".join(
        f"{i}. {ITEM_CATALOG.get(o, {}).get('display_hindi', o)}"
        for i, o in enumerate(options, 1)
    )
    options_text_telugu = "\n".join(
        f"{i}. {ITEM_CATALOG.get(o, {}).get('display_telugu', ITEM_CATALOG.get(o, {}).get('display_english', o))}"
        for i, o in enumerate(options, 1)
    )
    options_text_english = "\n".join(
        f"{i}. {ITEM_CATALOG.get(o, {}).get('display_english', o)}"
        for i, o in enumerate(options, 1)
    )
    options_text_kannada = "\n".join(
        f"{i}. {_KANNADA_DISPLAY.get(o, ITEM_CATALOG.get(o, {}).get('display_english', o))}"
        for i, o in enumerate(options, 1)
    )

    first_tamil = ITEM_CATALOG.get(options[0], {}).get("display_tamil", options[0])
    first_hindi = ITEM_CATALOG.get(options[0], {}).get("display_hindi", options[0])
    first_english = ITEM_CATALOG.get(options[0], {}).get("display_english", options[0])
    first_telugu = ITEM_CATALOG.get(options[0], {}).get("display_telugu",
                   ITEM_CATALOG.get(options[0], {}).get("display_english", options[0]))
    first_kannada = _KANNADA_DISPLAY.get(options[0],
                    ITEM_CATALOG.get(options[0], {}).get("display_english", options[0]))

    return {
        "needs_clarification": True,
        "original_text": stripped,
        "question_tamil": f"நீங்கள் சொல்வது '{first_tamil}'-ஆ? நம்பர் சொல்லுங்க:\n{options_text_tamil}",
        "question_hindi": f"आप '{first_hindi}' बोल रहे हैं? नंबर बताइए:\n{options_text_hindi}",
        "question_telugu": f"మీరు చెప్పింది '{first_telugu}'-ఆ? నంబర్ చెప్పండి:\n{options_text_telugu}",
        "question_kannada": f"ನೀವು ಹೇಳಿದ್ದು '{first_kannada}'-ಆ? ನಂಬರ್ ಹೇಳಿ:\n{options_text_kannada}",
        "question_english": f"Did you mean '{first_english}'? Reply with a number:\n{options_text_english}",
        "options": options,
    }


def normalize_item(text: str) -> str | dict:
    """Normalize an item name to its canonical item_id.

    Returns:
        str: canonical_id when match confidence >= 80%
        dict: clarification object when confidence is < 80% — either a
              suggestion to confirm (50-79%, options non-empty) or a plain
              "I didn't recognize this, please resend" prompt (< 50%, options
              empty). Never silently returns unrecognized raw text as a
              canonical_id — doing so used to fragment inventory_state with a
              brand-new "item" per garbled name.
    """
    if not text:
        return text

    cleaned = " ".join(text.lower().split())

    # 1. Exact match — 100% confidence
    if cleaned in ITEM_MAPPINGS:
        return ITEM_MAPPINGS[cleaned]

    # 2. Whole-word match (longest key first) — high confidence. "50 kilo maavu"
    # finds "maavu". A raw substring test also found "oil" inside "toilet
    # cleaner" and "mosquito coil" (-> sunflower_oil), "rai" inside "raisins"
    # and "grains" (-> mustard_seeds) and "bru" inside "brush" (-> bru_coffee).
    padded = f" {_WORD_SPLIT.sub(' ', cleaned)} "
    for key in _SORTED_KEYS:
        if f" {key} " in padded:
            return ITEM_MAPPINGS[key]

    # 3. Fuzzy match — check score
    results = process.extract(
        cleaned,
        ITEM_MAPPINGS.keys(),
        scorer=fuzz.ratio,
        limit=5,
    )

    # process.extract has no score_cutoff, so `results` is only empty when
    # ITEM_MAPPINGS itself is empty — that's a degenerate catalog state, not a
    # real "no match" outcome. The single, correctly-labeled "no match" path
    # is the score < CLARIFY_SCORE branch at the bottom of this function.
    if results:
        best_key, best_score, _ = results[0]

        # High confidence — return directly
        if best_score >= CONFIDENT_SCORE:
            return ITEM_MAPPINGS[best_key]

        # Medium confidence — suggest candidates, ask the owner to confirm
        if best_score >= CLARIFY_SCORE:
            seen = set()
            options = []
            for key, score, _ in results:
                cid = ITEM_MAPPINGS[key]
                if cid not in seen and score >= CLARIFY_SCORE:
                    seen.add(cid)
                    options.append(cid)
                if len(options) >= 3:
                    break
            return _build_item_clarification(text, options)

    # No reasonable match (score < CLARIFY_SCORE, or an empty catalog). Do NOT
    # mint a canonical_id from unrecognized text — ask the owner to confirm or
    # resend instead of silently fragmenting inventory_state.
    return _build_item_clarification(text, [])


def resolve_clarification(choice: str, options: list[str]) -> str | None:
    """Resolve a clarification reply to a canonical_id.

    Accepts: "1", "2", "3", "yes", "haan", "seri", "aama", first option name.
    Returns canonical_id or None if unresolvable.
    """
    choice_clean = choice.strip().lower()

    # Numeric choice
    if choice_clean.isdigit():
        idx = int(choice_clean) - 1
        if 0 <= idx < len(options):
            return options[idx]
        return None

    # Affirmative = pick first option
    affirmatives = {"yes", "y", "haan", "ha", "seri", "aama", "ok", "okay", "1st", "first"}
    if choice_clean in affirmatives:
        return options[0] if options else None

    # Try to match against option display names
    for opt in options:
        info = ITEM_CATALOG.get(opt, {})
        for field in ("display_tamil", "display_hindi", "display_english"):
            if info.get(field, "").lower() == choice_clean:
                return opt

    return None


def get_category(item_id: str) -> str:
    """Return the category for a canonical item_id."""
    info = ITEM_CATALOG.get(item_id)
    if info:
        return info["category"]
    return "other"


def get_brand_owner(item_id: str) -> str | None:
    """Return the brand owner for a canonical item_id."""
    info = ITEM_CATALOG.get(item_id)
    if info:
        return info["brand_owner"]
    return None


def get_item_info(item_id: str) -> dict:
    """Return full info dict for an item_id."""
    info = ITEM_CATALOG.get(item_id)
    if info:
        return {
            "category": info["category"],
            "brand_owner": info["brand_owner"],
            "display_tamil": info["display_tamil"],
            "display_hindi": info["display_hindi"],
            "display_english": info["display_english"],
        }
    return {
        "category": "other",
        "brand_owner": None,
        "display_tamil": item_id,
        "display_hindi": item_id,
        "display_english": item_id,
    }


def get_display_name(item_id: str, lang: str = "tamil") -> str:
    """Return display name in the given language (tamil/hindi/telugu/kannada/english).
    Falls back to english → item_id for missing translations."""
    # Tamil: check native-script dict first, then fall back to ITEM_CATALOG display_tamil
    if lang == "tamil":
        return _TAMIL_SCRIPT_DISPLAY.get(item_id) or (
            ITEM_CATALOG.get(item_id, {}).get("display_tamil")
            or ITEM_CATALOG.get(item_id, {}).get("display_english", item_id)
        )
    # Kannada: check dedicated display dict first, then fall back to english
    if lang == "kannada":
        return _KANNADA_DISPLAY.get(item_id) or (
            ITEM_CATALOG.get(item_id, {}).get("display_english", item_id)
        )
    info = ITEM_CATALOG.get(item_id)
    if info:
        name = info.get(f"display_{lang}")
        if name:
            return name
        # Telugu fallback: try english (not hindi — Telugu speakers don't necessarily know Hindi)
        if lang == "telugu":
            return info.get("display_english", item_id)
        return info.get("display_english", item_id)
    return item_id


if __name__ == "__main__":
    # ── Original 10 tests ──
    assert normalize_item("maavu") == "wheat_flour", f"Got: {normalize_item('maavu')}"
    assert normalize_item("Aata") == "wheat_flour", f"Got: {normalize_item('Aata')}"
    assert normalize_item("50 kilo maavu") == "wheat_flour", f"Got: {normalize_item('50 kilo maavu')}"
    assert normalize_item("parle g") == "parle_g_biscuit", f"Got: {normalize_item('parle g')}"
    assert normalize_item("Parle-G") == "parle_g_biscuit", f"Got: {normalize_item('Parle-G')}"
    assert normalize_item("paal") == "milk", f"Got: {normalize_item('paal')}"
    assert normalize_item("doodh") == "milk", f"Got: {normalize_item('doodh')}"
    assert normalize_item("haldi") == "turmeric", f"Got: {normalize_item('haldi')}"
    assert normalize_item("seb") == "apple", f"Got: {normalize_item('seb')}"
    assert normalize_item("vengayam") == "onion", f"Got: {normalize_item('vengayam')}"
    assert normalize_item("pyaaz") == "onion", f"Got: {normalize_item('pyaaz')}"

    # ── Fuzzy match tests ──
    assert normalize_item("mavu") == "wheat_flour", f"Got: {normalize_item('mavu')}"
    assert normalize_item("biscit") == "biscuit", f"Got: {normalize_item('biscit')}"
    assert normalize_item("suger") == "sugar", f"Got: {normalize_item('suger')}"

    # ── 20 brand tests ──
    assert normalize_item("surf excel") == "surf_excel_detergent", f"Got: {normalize_item('surf excel')}"
    assert normalize_item("sarf") == "surf_excel_detergent", f"Got: {normalize_item('sarf')}"
    assert normalize_item("aashirvaad") == "aashirvaad_atta", f"Got: {normalize_item('aashirvaad')}"
    assert normalize_item("tata tea") == "tata_tea", f"Got: {normalize_item('tata tea')}"
    assert normalize_item("red label") == "red_label_tea", f"Got: {normalize_item('red label')}"
    assert normalize_item("bru coffee") == "bru_coffee", f"Got: {normalize_item('bru coffee')}"
    assert normalize_item("nescafe") == "nescafe", f"Got: {normalize_item('nescafe')}"
    assert normalize_item("amul butter") == "amul_butter", f"Got: {normalize_item('amul butter')}"
    assert normalize_item("thums up") == "thums_up", f"Got: {normalize_item('thums up')}"
    assert normalize_item("frooti") == "frooti", f"Got: {normalize_item('frooti')}"
    assert normalize_item("good day") == "britannia_good_day", f"Got: {normalize_item('good day')}"
    assert normalize_item("mdh masala") == "mdh_masala", f"Got: {normalize_item('mdh masala')}"
    assert normalize_item("sakthi masala") == "sakthi_masala", f"Got: {normalize_item('sakthi masala')}"
    assert normalize_item("goldwinner") == "goldwinner_oil", f"Got: {normalize_item('goldwinner')}"
    assert normalize_item("dairy milk") == "dairy_milk", f"Got: {normalize_item('dairy milk')}"
    assert normalize_item("kitkat") == "kitkat", f"Got: {normalize_item('kitkat')}"
    assert normalize_item("tata salt") == "tata_salt", f"Got: {normalize_item('tata salt')}"
    assert normalize_item("gold flake") == "gold_flake", f"Got: {normalize_item('gold flake')}"
    assert normalize_item("bisleri") == "bisleri", f"Got: {normalize_item('bisleri')}"
    assert normalize_item("yippee") == "yippee_noodles", f"Got: {normalize_item('yippee')}"

    # ── Category & brand_owner tests ──
    assert get_category("surf_excel_detergent") == "detergent"
    assert get_brand_owner("surf_excel_detergent") == "HUL"
    assert get_brand_owner("parle_g_biscuit") == "Parle"
    assert get_brand_owner("wheat_flour") is None
    assert get_category("amul_butter") == "dairy"
    assert get_brand_owner("amul_butter") == "Amul"

    # ── Clarification tests ──
    # Gibberish should return original text (no clarification needed)
    result = normalize_item("xyzzyflurb123")
    assert isinstance(result, str), f"Expected str for gibberish, got: {type(result)}"

    # ── Display name tests ──
    assert get_display_name("wheat_flour", "tamil") == "Godhumai maavu"
    assert get_display_name("rice", "hindi") == "Chawal"
    assert get_display_name("onion", "english") == "Onion"

    # ── get_item_info tests ──
    info = get_item_info("amul_butter")
    assert info["category"] == "dairy"
    assert info["brand_owner"] == "Amul"
    assert info["display_tamil"] == "Amul vennai"

    # ── resolve_clarification tests ──
    test_options = ["wheat_flour", "maida", "rava"]
    assert resolve_clarification("1", test_options) == "wheat_flour"
    assert resolve_clarification("2", test_options) == "maida"
    assert resolve_clarification("3", test_options) == "rava"
    assert resolve_clarification("yes", test_options) == "wheat_flour"
    assert resolve_clarification("seri", test_options) == "wheat_flour"
    assert resolve_clarification("haan", test_options) == "wheat_flour"
    assert resolve_clarification("99", test_options) is None

    # Count totals
    print(f"Total mappings: {len(ITEM_MAPPINGS)}")
    print(f"Total catalog items: {len(ITEM_CATALOG)}")
    print(f"All tests passed!")
