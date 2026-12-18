"""SAMPLE data for demo mode. Restaurants, menus and campuses here are fictional
and are always labelled "Demo" in the UI. Run: ``python -m app.db.seed``."""

from __future__ import annotations

import logging

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Campus, MenuCategory, MenuItem, OrderWindow, PickupLocation, Restaurant, User

log = logging.getLogger("campusbite.seed")

DEMO_PASSWORD = "campusbite123"  # demo accounts only (local auth mode)


def img(pid: str, w: int = 800) -> str:
    return f"https://images.unsplash.com/{pid}?auto=format&fit=crop&w={w}&q=70"


SIZE_PIZZA = {"groupId": "size", "name": "Size", "variations": [
    {"id": "reg", "name": "Regular (4 slices)", "price": 0, "default": 1},
    {"id": "med", "name": "Medium (6 slices)", "price": 120},
    {"id": "lrg", "name": "Large (8 slices)", "price": 230}]}
CRUST = {"groupId": "crust", "name": "Crust", "variations": [
    {"id": "classic", "name": "Classic hand tossed", "price": 0, "default": 1},
    {"id": "thin", "name": "Thin crust", "price": 30},
    {"id": "cheese", "name": "Cheese burst", "price": 90}]}
TOPPINGS = {"groupId": "toppings", "groupName": "Extra toppings", "minAddons": 0, "maxAddons": 4, "choices": [
    {"id": "olives", "name": "Black olives", "price": 35}, {"id": "jalapeno", "name": "Jalapeños", "price": 35},
    {"id": "paneer", "name": "Paneer cubes", "price": 50}, {"id": "xcheese", "name": "Extra cheese", "price": 60}]}
DIPS = {"groupId": "dips", "groupName": "Dips", "minAddons": 0, "maxAddons": 2, "choices": [
    {"id": "garlic", "name": "Garlic dip", "price": 25}, {"id": "peri", "name": "Peri-peri dip", "price": 25}]}
BIRYANI_SIZE = {"groupId": "portion", "name": "Portion", "variations": [
    {"id": "half", "name": "Half (serves 1)", "price": 0, "default": 1},
    {"id": "full", "name": "Full (serves 2)", "price": 110},
    {"id": "family", "name": "Family pack (serves 4)", "price": 330}]}
BIRYANI_SIDES = {"groupId": "sides", "groupName": "Add sides", "minAddons": 0, "maxAddons": 3, "choices": [
    {"id": "raita", "name": "Extra raita", "price": 25}, {"id": "salan", "name": "Mirchi ka salan", "price": 35},
    {"id": "egg", "name": "Boiled egg", "price": 20}]}
SPICE = {"groupId": "spice", "name": "Spice level", "variations": [
    {"id": "mild", "name": "Mild", "price": 0, "default": 1}, {"id": "medium", "name": "Medium", "price": 0},
    {"id": "hot", "name": "Hot", "price": 0}]}
BURGER_ADD = {"groupId": "extras", "groupName": "Make it better", "minAddons": 0, "maxAddons": 3, "choices": [
    {"id": "cheese", "name": "Cheese slice", "price": 30}, {"id": "fries", "name": "Side of fries", "price": 70},
    {"id": "coke", "name": "Cold drink", "price": 50}]}
MOMO_PREP = {"groupId": "prep", "name": "Style", "variations": [
    {"id": "steamed", "name": "Steamed", "price": 0, "default": 1}, {"id": "fried", "name": "Fried", "price": 20},
    {"id": "tandoori", "name": "Tandoori", "price": 40}]}
MOMO_PCS = {"groupId": "pieces", "name": "Pieces", "variations": [
    {"id": "p6", "name": "6 pieces", "price": 0, "default": 1}, {"id": "p12", "name": "12 pieces", "price": 90}]}

RESTAURANTS = [
    {
        "name": "Biryani Junction", "image": "photo-1563379091339-03b21ab4a4f8", "cuisines": ["Biryani", "Hyderabadi"],
        "area": "Main Gate", "rating": 4.4, "count": "5K+", "eta": 32, "cost": 40000, "veg": False,
        "offer": "20% OFF up to ₹60",
        "menu": {
            "Biryani": [
                ("Chicken Dum Biryani", "Slow-cooked basmati with tender chicken and saffron.", 220, False, True,
                 "photo-1589302168068-964664d93dc0", {"variantsV2": [BIRYANI_SIZE], "addons": [BIRYANI_SIDES]}, 1),
                ("Paneer Biryani", "Fragrant rice layered with masala paneer.", 180, True, True,
                 "photo-1631515243349-e0cb75fb8d3a", {"variantsV2": [BIRYANI_SIZE], "addons": [BIRYANI_SIDES]}, 1),
                ("Veg Dum Biryani", "Seasonal vegetables, mint and fried onions.", 160, True, False,
                 "photo-1563379091339-03b21ab4a4f8", {"variantsV2": [BIRYANI_SIZE]}, 1),
            ],
            "Starters": [
                ("Chicken 65", "Crispy, spicy fried chicken bites.", 190, False, False, "photo-1599487488170-d11ec9c172f0",
                 {"variantsV2": [SPICE]}, 2),
                ("Veg Manchurian Dry", "Vegetable dumplings tossed in Indo-Chinese sauce.", 150, True, False, None, {}, 2),
            ],
            "Beverages": [("Masala Chaas", "Spiced buttermilk.", 40, True, False, None, {}, 1)],
        },
    },
    {
        "name": "Crust & Co. Pizzeria", "image": "photo-1513104890138-7c749659a591", "cuisines": ["Pizza", "Italian"],
        "area": "Hostel Block C", "rating": 4.3, "count": "3K+", "eta": 28, "cost": 50000, "veg": False,
        "offer": "Buy 1 Get 1 on Medium pizzas",
        "menu": {
            "Pizzas": [
                ("Farmhouse Pizza", "Capsicum, onion, tomato, mushroom and mozzarella.", 249, True, True,
                 "photo-1574071318508-1cdbab80d002", {"variantsV2": [SIZE_PIZZA, CRUST], "addons": [TOPPINGS]}, 2),
                ("Margherita", "Classic tomato, basil and mozzarella.", 199, True, False,
                 "photo-1565299624946-b28f40a0ae38", {"variantsV2": [SIZE_PIZZA, CRUST], "addons": [TOPPINGS]}, 2),
                ("Chicken Tikka Pizza", "Tandoori chicken, onion and green chilli.", 299, False, True,
                 "photo-1513104890138-7c749659a591", {"variantsV2": [SIZE_PIZZA, CRUST], "addons": [TOPPINGS]}, 2),
            ],
            "Sides": [
                ("Garlic Breadsticks", "Baked with garlic butter.", 119, True, False, None, {"addons": [DIPS]}, 2),
                ("Pasta Arrabiata", "Penne in spicy tomato sauce.", 179, True, False, "photo-1529042410759-befb1204b468", {}, 1),
            ],
        },
    },
    {
        "name": "Burger Bunker", "image": "photo-1568901346375-23c9450c58cd", "cuisines": ["Burgers", "American"],
        "area": "Food Court", "rating": 4.1, "count": "2K+", "eta": 22, "cost": 35000, "veg": False, "offer": None,
        "menu": {
            "Burgers": [
                ("Crispy Veg Burger", "Crunchy veg patty with house mayo.", 129, True, True, "photo-1550547660-d9450f859349",
                 {"addons": [BURGER_ADD]}, 1),
                ("Classic Chicken Burger", "Grilled chicken, lettuce and smoky sauce.", 169, False, True,
                 "photo-1571091718767-18b5b1457add", {"addons": [BURGER_ADD]}, 1),
            ],
            "Sides": [("Peri-Peri Fries", "Crisp fries with peri-peri seasoning.", 99, True, False, None, {}, 1)],
        },
    },
    {
        "name": "Dosa Corner", "image": "photo-1630383249896-424e482df921", "cuisines": ["South Indian"],
        "area": "Library Road", "rating": 4.5, "count": "4K+", "eta": 20, "cost": 20000, "veg": True,
        "offer": "Free delivery above ₹199",
        "menu": {
            "Dosas": [
                ("Masala Dosa", "Crisp dosa with potato masala, chutneys and sambar.", 90, True, True,
                 "photo-1668236543090-82eba5ee5976", {}, 1),
                ("Ghee Podi Dosa", "Ghee-roasted with spicy gunpowder.", 110, True, False, "photo-1630383249896-424e482df921", {}, 1),
            ],
            "Tiffin": [("Idli Vada Combo", "2 idlis, 1 medu vada.", 80, True, False, None, {}, 1),
                       ("Filter Coffee", "Strong South Indian coffee.", 35, True, True, "photo-1509042239860-f550ce710b93", {}, 1)],
        },
    },
    {
        "name": "Wok Express", "image": "photo-1585032226651-759b368d7246", "cuisines": ["Chinese", "Momos"],
        "area": "Sports Complex", "rating": 4.0, "count": "1K+", "eta": 30, "cost": 30000, "veg": False,
        "offer": "Flat ₹50 OFF above ₹299",
        "menu": {
            "Momos": [("Veg Momos", "Juicy vegetable dumplings with red chutney.", 99, True, True,
                       "photo-1534422298391-e4f8c172dddb", {"variantsV2": [MOMO_PREP, MOMO_PCS]}, 1),
                      ("Chicken Momos", "Minced chicken dumplings.", 129, False, False, "photo-1496116218417-1a781b1c416c",
                       {"variantsV2": [MOMO_PREP, MOMO_PCS]}, 1)],
            "Rice & Noodles": [("Veg Fried Rice", "Wok-tossed rice with vegetables.", 150, True, True,
                                "photo-1512058564366-18510be2db19", {}, 1),
                               ("Hakka Noodles", "Classic stir-fried noodles.", 150, True, False,
                                "photo-1585032226651-759b368d7246", {}, 1)],
        },
    },
    {
        "name": "Roll Street", "image": "photo-1626777552726-4a6b54c97e46", "cuisines": ["Rolls", "North Indian"],
        "area": "Main Gate", "rating": 4.2, "count": "2K+", "eta": 25, "cost": 25000, "veg": False, "offer": None,
        "menu": {
            "Rolls": [("Chicken Roll", "Tandoori chicken wrapped in a flaky paratha.", 140, False, True,
                       "photo-1626777552726-4a6b54c97e46", {"variantsV2": [SPICE]}, 1),
                      ("Paneer Tikka Roll", "Charred paneer, onions and mint chutney.", 130, True, False, None,
                       {"variantsV2": [SPICE]}, 1)],
            "Curries": [("Butter Naan + Paneer Curry", "2 butter naans with paneer butter masala.", 220, True, True,
                         "photo-1631452180519-c014fe946bc7", {}, 1)],
        },
    },
    {
        "name": "Thali House", "image": "photo-1546833999-b9f581a1996d", "cuisines": ["North Indian", "Thali"],
        "area": "Hostel Block A", "rating": 4.3, "count": "3K+", "eta": 35, "cost": 30000, "veg": True,
        "offer": "Student thali ₹149",
        "menu": {
            "Thalis": [("Student Veg Thali", "2 rotis, rice, dal, sabzi, salad and sweet.", 149, True, True,
                        "photo-1546833999-b9f581a1996d", {}, 1),
                       ("Deluxe Thali", "Paneer sabzi, dal makhani, jeera rice, 3 rotis, dessert.", 229, True, False,
                        "photo-1610192244261-3f33de3f55e4", {}, 1)],
            "Breads": [("Butter Naan", "Tandoor-baked.", 40, True, False, None, {}, 1)],
        },
    },
    {
        "name": "Sugar Rush Desserts", "image": "photo-1563805042-7684c019e1cb", "cuisines": ["Desserts", "Ice Cream"],
        "area": "Food Court", "rating": 4.6, "count": "1K+", "eta": 18, "cost": 20000, "veg": True, "offer": None,
        "menu": {"Desserts": [("Chocolate Brownie Sundae", "Warm brownie with vanilla ice cream.", 149, True, True,
                               "photo-1563805042-7684c019e1cb", {}, 1),
                              ("Choco Chip Cookies (4)", "Freshly baked.", 99, True, False, "photo-1558961363-fa8fdf82db35", {}, 2)]},
    },
    {
        "name": "Midnight Cafe", "image": "photo-1461023058943-07fcbe16d735", "cuisines": ["Cafe", "Beverages"],
        "area": "Library Road", "rating": 4.0, "count": "800+", "eta": 25, "cost": 25000, "veg": True, "offer": None,
        "open": False,
        "menu": {"Coffee": [("Cold Coffee", "Thick and creamy.", 120, True, False, "photo-1461023058943-07fcbe16d735", {}, 1)]},
    },
]


def seed_if_empty() -> None:
    db = SessionLocal()
    try:
        if db.scalar(select(Campus.id).limit(1)) is not None:
            return
        log.info("Seeding SAMPLE demo data")
        campus = Campus(name="Greenfield Institute of Technology", slug="greenfield-it", city="Bengaluru",
                        latitude=12.9716, longitude=77.5946, settings={"sample": True})
        db.add(campus)
        db.flush()
        for name, desc in [("Main Gate", "Security cabin at the main entrance"),
                           ("Hostel Block A Lobby", "Ground floor reception"),
                           ("Library Steps", "Front steps of the central library"),
                           ("Food Court Entrance", "Near the north parking")]:
            db.add(PickupLocation(campus_id=campus.id, name=name, description=desc))
        for name, s, e in [("Breakfast", "07:30", "10:00"), ("Lunch", "12:00", "14:30"),
                           ("Evening snacks", "16:30", "18:30"), ("Dinner", "19:30", "23:00")]:
            db.add(OrderWindow(campus_id=campus.id, name=name, start_time=s, end_time=e))
        campus2 = Campus(name="Riverside College of Arts & Science", slug="riverside-cas", city="Chennai",
                         latitude=13.0827, longitude=80.2707, settings={"sample": True})
        db.add(campus2)
        db.flush()
        db.add(PickupLocation(campus_id=campus2.id, name="Admin Block", description="Front lawn"))
        db.add(OrderWindow(campus_id=campus2.id, name="Lunch", start_time="12:30", end_time="14:00"))

        pw = hash_password(DEMO_PASSWORD)
        for name, email, admin, prefs in [
            ("Aditi Sharma", "aditi@demo.campusbite.app", False, ["veg"]),
            ("Priya Nair", "priya@demo.campusbite.app", False, ["non-veg", "spicy"]),
            ("Rahul Verma", "rahul@demo.campusbite.app", False, ["veg"]),
            ("Karthik Iyer", "karthik@demo.campusbite.app", False, ["veg", "no-onion-garlic"]),
            ("Campus Admin", "admin@demo.campusbite.app", True, []),
        ]:
            db.add(User(name=name, email=email, password_hash=pw, campus_id=campus.id, is_admin=admin, is_demo=True,
                        food_preferences=prefs, phone=None))

        for r in RESTAURANTS:
            rest = Restaurant(name=r["name"], image_url=img(r["image"]), cuisines=r["cuisines"], area=r["area"],
                              rating=r["rating"], rating_count=r["count"], delivery_minutes=r["eta"],
                              cost_for_two_paise=r["cost"], is_veg_only=r["veg"], offer_text=r["offer"],
                              is_open=r.get("open", True), campus_id=campus.id)
            db.add(rest)
            db.flush()
            for pos, (cat, items) in enumerate(r["menu"].items()):
                c = MenuCategory(restaurant_id=rest.id, name=cat, position=pos)
                db.add(c)
                db.flush()
                for name, desc, price, veg, best, image, cz, serves in items:
                    db.add(MenuItem(restaurant_id=rest.id, category_id=c.id, name=name, description=desc,
                                    price_paise=price * 100, is_veg=veg, is_bestseller=best,
                                    image_url=img(image, 400) if image else None, customizations=cz, serves=serves))
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    seed_if_empty()
