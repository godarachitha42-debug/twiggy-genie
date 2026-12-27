from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional
from pathlib import Path
import json, uuid, math, time, threading

ROOT = Path(__file__).resolve().parents[1] / "twiggy_genie_v1"
restaurants = {r["id"]: r for r in json.loads((ROOT / "restaurants.json").read_text())}
dishes = {d["id"]: d for d in json.loads((ROOT / "dishes.json").read_text())}
users, carts, orders, confirmations = {}, {}, {}, {}
app = FastAPI(title="Twiggy Commerce API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

class Profile(BaseModel):
    diet: str = "veg"
    allergens: list[str] = []
    city: str = "Hyderabad"
    budget: int = 500
    address: str = ""

class AddItem(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)

class PreviewRequest(BaseModel):
    address: Optional[str] = None

def user_for(token: Optional[str]):
    if not token or token not in users:
        raise HTTPException(401, "A valid Bearer token is required")
    return users[token]

def distance_km(a, b):
    # Haversine distance. In this dataset no user GPS coordinates are provided,
    # so the simulator uses a documented city-centre approximation.
    centres = {
        "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777),
        "Delhi": (28.6139, 77.2090), "Hyderabad": (17.3850, 78.4867),
        "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567)
    }
    p1, p2 = (a["lat"], a["lng"]), centres.get(b, (17.3850, 78.4867))
    lat1, lon1, lat2, lon2 = map(math.radians, [*p1, *p2])
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371 * 2 * math.asin(math.sqrt(h))

def eta_for(r, city):
    km = distance_km(r, city)
    return int( math.ceil(km / 25 * 60) + 10 )  # 25 km/h city travel + 10 min handoff

def diet_ok(d, diet):
    v = d["veg_type"]
    if diet == "veg": return v == "veg"
    if diet == "jain": return v == "veg" and bool(d.get("jain_friendly"))
    if diet == "eggetarian": return v in ("veg", "egg")
    return True

def safe_dish(d, profile):
    allergens = {x.lower() for x in profile.get("allergens", [])}
    item_allergens = {x.lower() for x in d.get("allergens", [])}
    return diet_ok(d, profile["diet"]) and not (allergens & item_allergens)

def cart_total(cart):
    return sum(dishes[i]["price"] * q for i, q in cart.items())

@app.get("/health")
def health():
    return {"ok": True, "restaurants": len(restaurants), "dishes": len(dishes)}

@app.post("/api/eval/token")
def eval_token(profile: Profile):
    token = "twg_" + uuid.uuid4().hex
    users[token] = profile.model_dump()
    carts[token] = {}
    return {"token": token}

@app.post("/api/auth/signup")
def signup(profile: Profile):
    return eval_token(profile)

@app.post("/api/auth/login")
def login(profile: Profile):
    # Demo login creates a fresh isolated session; production should use hashed credentials.
    return eval_token(profile)

@app.get("/api/profile")
def get_profile(authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    return user_for(token)

@app.patch("/api/profile")
def update_profile(profile: Profile, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    user_for(token); users[token] = profile.model_dump()
    return users[token]

@app.get("/api/restaurants")
def search_restaurants(city: str = "", cuisine: str = "", min_rating: float = 0,
                       max_price: int = 100000, veg: bool = False,
                       max_eta: int = 10000, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    u = user_for(token)
    city = city or u["city"]
    result = []
    for r in restaurants.values():
        if r["city"].lower() != city.lower() or not r["is_open"]: continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower(): continue
        if r["rating"] < min_rating: continue
        menu = [d for d in dishes.values() if d["restaurant_id"] == r["id"]]
        if veg: menu = [d for d in menu if safe_dish(d, u)]
        if not menu or min(d["price"] for d in menu) > max_price: continue
        eta = min(eta_for(r, city) + d["prep_minutes"] for d in menu)
        if eta > max_eta: continue
        result.append({**r, "delivery_eta_minutes": eta})
    return sorted(result, key=lambda x: (-x["rating"], x["delivery_eta_minutes"]))

@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    u = user_for(token)
    if restaurant_id not in restaurants: raise HTTPException(404, "Restaurant not found")
    r = restaurants[restaurant_id]
    menu = [d for d in dishes.values() if d["restaurant_id"] == restaurant_id]
    return {"restaurant": r, "dishes": menu, "safe_dishes": [d for d in menu if safe_dish(d, u)]}

@app.post("/api/cart/items")
def add_to_cart(item: AddItem, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    u = user_for(token)
    d = dishes.get(item.dish_id)
    if not d: raise HTTPException(404, "Dish not found")
    r = restaurants[d["restaurant_id"]]
    if not r["is_open"]: raise HTTPException(409, "Restaurant is closed")
    if not safe_dish(d, u): raise HTTPException(422, "Diet or allergen safety rule blocked this dish")
    cart = carts[token]
    cart[item.dish_id] = cart.get(item.dish_id, 0) + item.quantity
    if cart_total(cart) > 2000:
        cart[item.dish_id] -= item.quantity
        if cart[item.dish_id] <= 0: cart.pop(item.dish_id, None)
        raise HTTPException(409, "Cart exceeds ₹2,000. Ask the user for explicit renewed approval.")
    return view_cart(authorization)

@app.get("/api/cart")
def view_cart(authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    user_for(token)
    rows = []
    for did, qty in carts[token].items():
        d = dishes[did]
        rows.append({"dish": d, "restaurant": restaurants[d["restaurant_id"]], "quantity": qty,
                     "line_total": d["price"] * qty})
    return {"items": rows, "total": cart_total(carts[token])}

@app.delete("/api/cart/items/{dish_id}")
def remove_from_cart(dish_id: str, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    user_for(token); carts[token].pop(dish_id, None)
    return view_cart(authorization)

@app.post("/api/orders/preview")
def preview_order(body: PreviewRequest, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    u = user_for(token); cart = carts[token]
    if not cart: raise HTTPException(400, "Cart is empty")
    total = cart_total(cart)
    if total > 2000: raise HTTPException(409, "Orders above ₹2,000 require renewed user confirmation")
    rows = []
    for did, qty in cart.items():
        d = dishes[did]; r = restaurants[d["restaurant_id"]]
        if not r["is_open"]: raise HTTPException(409, f"{r['name']} is closed")
        if not safe_dish(d, u): raise HTTPException(422, "Cart contains an unsafe item")
        rows.append({"dish_id": did, "name": d["name"], "quantity": qty, "price": d["price"]})
    cid = uuid.uuid4().hex
    confirmations[cid] = {"token": token, "expires": time.time()+300, "cart": dict(cart),
                          "address": body.address or u.get("address", "")}
    return {"confirmation_id": cid, "expires_in_seconds": 300, "items": rows, "total": total,
            "message": "Review this cart and explicitly confirm before placing the order."}

@app.post("/api/orders/place")
def place_order(payload: dict, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    user_for(token)
    cid = payload.get("confirmation_id")
    c = confirmations.get(cid)
    if not c or c["token"] != token or c["expires"] < time.time():
        raise HTTPException(409, "Missing, invalid, expired or user-mismatched confirmation id")
    if c["cart"] != carts[token]:
        raise HTTPException(409, "Cart changed after preview; preview again")
    oid = "TWG-" + uuid.uuid4().hex[:8].upper()
    orders[oid] = {"order_id": oid, "user_token": token, "items": dict(c["cart"]),
                   "status": "PLACED", "created_at": time.time(), "history": ["PLACED"]}
    confirmations.pop(cid, None); carts[token] = {}
    return {"order_id": oid, "status": "PLACED"}

@app.get("/api/orders/{order_id}")
def track_order(order_id: str, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    user_for(token)
    o = orders.get(order_id)
    if not o or o["user_token"] != token: raise HTTPException(404, "Order not found")
    return {k:v for k,v in o.items() if k != "user_token"}

@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str, authorization: str = Header(None)):
    token = authorization.replace("Bearer ", "") if authorization else None
    user_for(token); o = orders.get(order_id)
    if not o or o["user_token"] != token: raise HTTPException(404, "Order not found")
    if o["status"] not in ("PLACED", "ACCEPTED"): raise HTTPException(409, "Order can no longer be cancelled")
    o["status"] = "CANCELLED"; o["history"].append("CANCELLED")
    return {"order_id": order_id, "status": o["status"]}

def simulator():
    stages = ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    while True:
        time.sleep(20)
        now = time.time()
        for o in orders.values():
            if o["status"] in stages or o["status"] == "PLACED":
                age = now - o["created_at"]
                idx = min(int(age // 20), 4)
                if idx > 0 and idx <= len(stages):
                    nxt = stages[idx-1]
                    if o["status"] != nxt and o["status"] not in ("DELIVERED", "CANCELLED"):
                        o["status"] = nxt; o["history"].append(nxt)

threading.Thread(target=simulator, daemon=True).start()
