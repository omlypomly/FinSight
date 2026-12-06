"""Static reference data for the synthetic transaction generator.

Everything here is *fictional*: merchant names are invented, and no real
customer or company data is used. The numbers (amount medians, hourly
patterns, persona spending mixes) are hand-tuned so the generated data has the
shape of real card data: log-normal amounts, strong daily rhythms, habitual
merchants and recurring bills.
"""

from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------------- #
# Hour-of-day profiles (24 relative weights, index = hour)
# --------------------------------------------------------------------------- #

_DAYTIME = [0, 0, 0, 0, 0, 0, 1, 2, 4, 6, 8, 9, 10, 9, 8, 8, 9, 10, 10, 8, 5, 3, 1, 0]
_MORNING = [0, 0, 0, 0, 0, 1, 4, 10, 12, 9, 6, 4, 3, 3, 2, 2, 1, 1, 0, 0, 0, 0, 0, 0]
_MEALS = [0, 0, 0, 0, 0, 0, 1, 2, 2, 1, 2, 6, 10, 8, 3, 2, 3, 7, 10, 9, 6, 3, 1, 1]
_EVENING = [1, 0, 0, 0, 0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 4, 5, 7, 9, 10, 8, 5, 3]
_COMMUTE = [0, 0, 0, 0, 0, 2, 6, 10, 8, 4, 3, 3, 4, 3, 3, 5, 8, 10, 7, 4, 3, 3, 2, 1]
_ONLINE = [2, 1, 1, 0, 0, 0, 1, 2, 3, 4, 5, 5, 6, 6, 5, 5, 5, 6, 7, 8, 9, 9, 7, 4]


@dataclass(frozen=True)
class Category:
    """A spending category and how purchases in it are distributed."""

    name: str
    median_amount: float  # median of the log-normal amount distribution (CAD)
    sigma: float  # log-space std dev: higher = heavier right tail
    hours: list[int]
    online_share: float  # probability a purchase is card-not-present
    min_amount: float = 1.0


# Discretionary categories: generated stochastically from persona weights.
CATEGORIES: dict[str, Category] = {
    c.name: c
    for c in [
        Category("groceries", 68.0, 0.55, _DAYTIME, 0.08, 3.0),
        Category("dining", 31.0, 0.60, _MEALS, 0.15, 6.0),
        Category("coffee", 5.8, 0.30, _MORNING, 0.05, 2.0),
        Category("transport", 16.0, 0.65, _COMMUTE, 0.40, 3.0),
        Category("fuel", 62.0, 0.30, _DAYTIME, 0.0, 15.0),
        Category("shopping", 54.0, 0.90, _DAYTIME, 0.45, 4.0),
        Category("electronics", 140.0, 0.85, _DAYTIME, 0.55, 10.0),
        Category("entertainment", 34.0, 0.65, _EVENING, 0.40, 5.0),
        Category("health", 27.0, 0.70, _DAYTIME, 0.10, 4.0),
        Category("travel", 380.0, 0.80, _ONLINE, 0.85, 40.0),
        # Rare for most people, but legitimately used by some. Fraud also
        # targets these, so they are deliberately *not* exclusive to anomalies.
        Category("money_services", 120.0, 0.80, _DAYTIME, 0.70, 20.0),
    ]
}

# Categories that only appear through recurring/scheduled logic.
RECURRING_CATEGORIES = ("income", "housing", "utilities", "subscriptions")


@dataclass(frozen=True)
class Persona:
    """A customer archetype controlling volume, mix and scale of spending."""

    name: str
    share: float  # fraction of customers with this persona
    daily_txn_rate: float  # mean discretionary transactions per day
    category_weights: dict[str, float]
    spend_multiplier: tuple[float, float]  # range applied to category medians
    annual_income: tuple[float, float]  # CAD
    housing_cost: tuple[float, float]  # monthly rent / mortgage
    subscriptions: tuple[int, int]  # how many monthly subscriptions
    trips_per_year: float
    pay_frequency: str = "biweekly"  # or "monthly"
    weekend_boost: float = 1.2


PERSONAS: dict[str, Persona] = {
    p.name: p
    for p in [
        Persona(
            "student",
            0.18,
            2.0,
            {"groceries": 2, "dining": 4, "coffee": 5, "transport": 4, "shopping": 2,
             "electronics": 0.4, "entertainment": 3, "health": 0.5, "travel": 0.1,
             "money_services": 0.15},
            (0.55, 0.8),
            (18_000, 30_000),  # part-time work + student aid
            (400, 900),  # shared housing
            (1, 3),
            0.5,
            pay_frequency="biweekly",
            weekend_boost=1.35,
        ),
        Persona(
            "young_professional",
            0.30,
            2.6,
            {"groceries": 3, "dining": 4, "coffee": 4, "transport": 3, "fuel": 1,
             "shopping": 3, "electronics": 0.6, "entertainment": 2.5, "health": 1,
             "travel": 0.35, "money_services": 0.2},
            (0.9, 1.25),
            (55_000, 95_000),
            (1_500, 2_500),
            (2, 5),
            1.5,
        ),
        Persona(
            "family",
            0.27,
            3.0,
            {"groceries": 6, "dining": 2.5, "coffee": 1.5, "transport": 1, "fuel": 3,
             "shopping": 4, "electronics": 0.5, "entertainment": 1.5, "health": 2,
             "travel": 0.25, "money_services": 0.15},
            (1.05, 1.45),
            (80_000, 150_000),
            (1_900, 3_400),
            (3, 6),
            1.0,
        ),
        Persona(
            "retiree",
            0.15,
            1.4,
            {"groceries": 6, "dining": 2, "coffee": 2, "transport": 0.8, "fuel": 1.5,
             "shopping": 2, "electronics": 0.2, "entertainment": 1, "health": 4,
             "travel": 0.4, "money_services": 0.1},
            (0.8, 1.15),
            (35_000, 70_000),
            (900, 1_800),
            (1, 3),
            1.2,
            pay_frequency="monthly",
            weekend_boost=1.0,
        ),
        Persona(
            "high_earner",
            0.10,
            3.2,
            {"groceries": 3, "dining": 5, "coffee": 3, "transport": 2.5, "fuel": 1,
             "shopping": 4, "electronics": 1.2, "entertainment": 2.5, "health": 1,
             "travel": 1.0, "money_services": 0.3},
            (1.6, 2.6),
            (170_000, 350_000),
            (3_200, 6_500),
            (3, 7),
            3.0,
        ),
    ]
}


@dataclass(frozen=True)
class City:
    name: str
    region: str
    country: str


HOME_CITIES = [
    City("Toronto", "ON", "CA"),
    City("Montreal", "QC", "CA"),
    City("Vancouver", "BC", "CA"),
    City("Calgary", "AB", "CA"),
    City("Ottawa", "ON", "CA"),
    City("Edmonton", "AB", "CA"),
    City("Winnipeg", "MB", "CA"),
    City("Kingston", "ON", "CA"),
    City("Halifax", "NS", "CA"),
    City("Waterloo", "ON", "CA"),
]
# Relative population weights for home cities, same order as HOME_CITIES.
HOME_CITY_WEIGHTS = [28, 18, 14, 8, 7, 7, 5, 3, 4, 6]

# Destinations for legitimate travel (so "foreign" is not trivially fraud).
TRAVEL_DESTINATIONS = [
    City("New York", "NY", "US"),
    City("Seattle", "WA", "US"),
    City("Orlando", "FL", "US"),
    City("Chicago", "IL", "US"),
    City("London", "ENG", "GB"),
    City("Paris", "IDF", "FR"),
    City("Mexico City", "CDMX", "MX"),
    City("Tokyo", "13", "JP"),
]
TRAVEL_DESTINATION_WEIGHTS = [8, 4, 5, 4, 3, 2, 3, 1]

# Locations used only by injected fraud (high-risk, never visited legitimately).
FRAUD_LOCATIONS = [
    City("Lagos", "LA", "NG"),
    City("Bucharest", "B", "RO"),
    City("Jakarta", "JK", "ID"),
    City("Sao Paulo", "SP", "BR"),
    City("Kyiv", "30", "UA"),
]

# Suffixes used to name local merchants in travel / fraud destinations,
# e.g. "Paris Bistro" or "Lagos Electronics Hub".
DESTINATION_SUFFIXES: dict[str, str] = {
    "dining": "Bistro",
    "groceries": "Corner Market",
    "coffee": "Cafe",
    "transport": "Taxi",
    "shopping": "Boutique",
    "entertainment": "Museum & Tours",
    "electronics": "Electronics Hub",
}

# Fictional merchant names per category.
MERCHANT_NAMES: dict[str, list[str]] = {
    "groceries": ["Maple Basket Market", "Northern Harvest Grocers", "Greenfield Foods",
                  "Lakeside Provisions", "Cedar & Salt Grocery", "Union Fresh Market",
                  "Prairie Pantry", "Harbourview Foods"],
    "dining": ["Ember Kitchen", "The Copper Fork", "Saffron Lane", "Pho Rapid",
               "Northside Pizza Co.", "Granite Grill", "Little Lisbon Cafe",
               "Bento Box Express", "Smoke & Cedar BBQ", "Taqueria Verde"],
    "coffee": ["Daily Grind Coffee", "Steamline Espresso", "Two Beans Cafe",
               "Morning Ritual Roasters", "Kettle & Crumb"],
    "transport": ["MetroLink Transit", "SwiftRide", "CityCab Co-op", "ParkSmart",
                  "RailNorth"],
    "fuel": ["Polar Petroleum", "TrueNorth Fuel", "Highway 401 Gas Bar", "Summit Energy"],
    "shopping": ["Brightline Department Store", "Threadworks Apparel", "Homestead Goods",
                 "ParcelPeak Online", "Oak & Iron Hardware", "Boreal Outfitters",
                 "Lumen Home Decor"],
    "electronics": ["Circuit Harbour", "PixelPoint Electronics", "VoltCart Online",
                    "Northern Byte"],
    "entertainment": ["Starlight Cinemas", "Arcadia Bowling", "Ticketwave",
                      "Riverside Live", "GameVault Online"],
    "health": ["Wellspring Pharmacy", "CareFirst Drugs", "Brightsmile Dental",
               "Pulse Fitness Club"],
    "travel": ["SkyMaple Airlines", "Aurora Air", "StayWell Hotels", "Voyagr Bookings",
               "Trailhead Car Rental"],
    "money_services": ["QuickSend Remit", "CoinHarbor Exchange", "GiftHub Cards",
                       "PayBridge Transfers"],
}

# Merchants in these categories are online-only and national (no home city).
ONLINE_ONLY_MERCHANTS = {
    "ParcelPeak Online", "VoltCart Online", "GameVault Online", "Ticketwave",
    "Voyagr Bookings", "QuickSend Remit", "CoinHarbor Exchange", "GiftHub Cards",
    "PayBridge Transfers",
}

SUBSCRIPTION_SERVICES: list[tuple[str, float]] = [
    ("StreamFlix Plus", 16.99),
    ("Tuneful Music", 10.99),
    ("CloudVault Storage", 3.99),
    ("Daily Ledger News", 12.00),
    ("FitTrack Premium", 9.99),
    ("GameCloud Pass", 14.99),
    ("CodeCraft Pro", 20.00),
    ("ReadMore eBooks", 8.99),
]

UTILITY_PROVIDERS = ["Northgrid Hydro", "Lakeshore Gas & Heat", "Telenorth Mobile",
                     "FibreWave Internet"]


@dataclass
class MerchantRecord:
    merchant_id: str
    name: str
    category: str
    city: str | None  # None = national/online
    country: str
    online_only: bool = False
