"""Generate SAMPLE flight, train and bus schedules and stays (hotels and more) into data/.

    .venv/bin/python -m app.synth_data

Everything here is fictional: airline, train and hotel names are invented so the
data can't be mistaken for a real operator's timetable or rates. Times and fares
are plausible but illustrative. Replace with real feeds (GDS/IRCTC/hotel APIs)
for production.
"""
from __future__ import annotations

import csv
import random
from pathlib import Path

from .config import get_settings

RNG = random.Random(7)
NOTE = "SAMPLE DATA - fictional, for demo only"
VALID = ("2027-01-01", "2027-12-31")

# ---------------------------------------------------------------- flights
ORIGINS = {  # city: (code, offset hours vs Delhi for long-haul westbound, eastbound)
    "Delhi": ("DEL", 0.0, 0.0), "Mumbai": ("BOM", -0.3, 0.6), "Bengaluru": ("BLR", 0.2, 0.3),
    "Hyderabad": ("HYD", 0.1, 0.4), "Chennai": ("MAA", 0.4, -0.1), "Kolkata": ("CCU", 0.8, -0.6),
}
# destination city: (code, country, base duration from Delhi in hours, direction, nonstop possible, typical via, base fare INR)
DESTS = {
    "Zurich": ("ZRH", "Switzerland", 8.8, "w", True, "Dubai", 52000),
    "Paris": ("CDG", "France", 9.3, "w", True, "Doha", 48000),
    "Rome": ("FCO", "Italy", 8.6, "w", False, "Dubai", 46000),
    "Athens": ("ATH", "Greece", 7.8, "w", False, "Abu Dhabi", 42000),
    "Dubai": ("DXB", "UAE", 3.6, "w", True, "", 14000),
    "Abu Dhabi": ("AUH", "UAE", 3.8, "w", True, "", 14500),
    "Denpasar (Bali)": ("DPS", "Indonesia", 7.6, "e", False, "Singapore", 26000),
    "Phuket": ("HKT", "Thailand", 5.2, "e", True, "", 17500),
    "Bangkok": ("BKK", "Thailand", 4.4, "e", True, "", 15000),
    "Krabi": ("KBV", "Thailand", 5.6, "e", False, "Bangkok", 18500),
    "Singapore": ("SIN", "Singapore", 5.6, "e", True, "", 19000),
    "Kuala Lumpur": ("KUL", "Malaysia", 5.4, "e", True, "", 16500),
    "Hanoi": ("HAN", "Vietnam", 4.2, "e", True, "", 17000),
    "Ho Chi Minh City": ("SGN", "Vietnam", 5.3, "e", True, "", 17500),
    "Kochi": ("COK", "India", 3.2, "d", True, "", 6200),
    "Jaipur": ("JAI", "India", 1.1, "d", True, "", 3800),
    "Udaipur": ("UDR", "India", 1.4, "d", True, "", 4600),
    "Port Blair (Andaman)": ("IXZ", "India", 3.4, "d", False, "Kolkata", 8200),
}
AIRLINES = {
    "d": [("IndiGlide", "6G"), ("AirVista", "VX"), ("SkyBharat", "SB")],
    "w": [("AirVista", "VX"), ("Gulf Skyways", "GS"), ("Alpine Connect", "AQ")],
    "e": [("Coral Air", "CR"), ("IndiGlide", "6G"), ("Lion Orchid Airways", "LO")],
}
DAYS_PATTERNS = ["Daily", "Daily", "Mon, Wed, Fri, Sun", "Tue, Thu, Sat", "Mon-Sat"]
TZ_DIFF = {"w": {"Zurich": -4.5, "Paris": -4.5, "Rome": -4.5, "Athens": -3.5, "Dubai": -1.5, "Abu Dhabi": -1.5},
           "e": {"Denpasar (Bali)": 2.5, "Phuket": 1.5, "Bangkok": 1.5, "Krabi": 1.5, "Singapore": 2.5,
                 "Kuala Lumpur": 2.5, "Hanoi": 1.5, "Ho Chi Minh City": 1.5}}


def _hhmm(h: float) -> str:
    h %= 24
    return f"{int(h):02d}:{int(round((h - int(h)) * 60)) % 60:02d}"


def _dur(h: float) -> str:
    return f"{int(h)}h {int(round((h - int(h)) * 60)):02d}m"


def flights() -> list[dict]:
    rows, used = [], set()
    for origin, (ocode, w_off, e_off) in ORIGINS.items():
        for dest, (dcode, country, base, direction, nonstop, via, fare) in DESTS.items():
            if dest.startswith("Kochi") and origin in ("Bengaluru", "Chennai"):
                continue  # short hops are usually by train/road; keep data varied
            offset = w_off if direction == "w" else e_off if direction == "e" else RNG.uniform(-0.6, 0.6)
            n = RNG.choice([1, 2, 2, 3])
            for k in range(n):
                airline, code = RNG.choice(AIRLINES[direction])
                stops = 0 if (nonstop and (origin in ("Delhi", "Mumbai") or RNG.random() < 0.5)) else 1
                v = via if stops else ""
                if stops and not v:
                    v = "Delhi" if origin != "Delhi" else "Mumbai"
                dur = max(1.0, base + offset + (2.5 + RNG.uniform(0, 2) if stops else 0) + RNG.uniform(-0.3, 0.3))
                dep = RNG.choice([1.5, 2.25, 6.0, 7.5, 9.75, 13.5, 16.0, 19.25, 21.5, 23.75])
                arr_local = dep + dur + TZ_DIFF.get(direction, {}).get(dest, 0.0)
                next_day = " (+1)" if arr_local >= 24 else ""
                while True:
                    no = f"{code} {RNG.randint(100, 999)}"
                    if no not in used:
                        used.add(no)
                        break
                f = int(round(fare * (1 + (0.12 if stops == 0 else -0.05) + RNG.uniform(-0.1, 0.15)) / 100) * 100)
                rows.append({
                    "flight_no": no, "airline": airline,
                    "origin_city": origin, "origin_code": ocode,
                    "destination_city": dest, "destination_code": dcode, "destination_country": country,
                    "departure_local": _hhmm(dep), "arrival_local": _hhmm(arr_local) + next_day,
                    "duration": _dur(dur), "stops": stops, "via": v,
                    "days_of_operation": RNG.choice(DAYS_PATTERNS),
                    "economy_fare_inr": f, "business_fare_inr": int(round(f * RNG.uniform(2.6, 3.4) / 100) * 100) if direction != "d" else "",
                    "checkin_baggage": "30 kg" if direction == "w" else "20 kg" if direction == "e" else "15 kg",
                    "valid_from": VALID[0], "valid_to": VALID[1], "note": NOTE,
                })
    rows.sort(key=lambda r: (r["origin_city"], r["destination_city"], r["departure_local"]))
    return rows


# ---------------------------------------------------------------- trains
TRAIN_ROUTES = [
    # country, from, from_code, to, to_code, hours, deps, names, classes (class: fare)
    ("India", "New Delhi", "NDLS", "Jaipur", "JP", 4.6, [6.08, 17.5], ["Amber Fort Express", "Pink City Shatabdi"], {"CC": 890, "EC": 1780}),
    ("India", "Jaipur", "JP", "Udaipur City", "UDZ", 6.9, [6.2, 22.1], ["Mewar Lakes Express", "Aravalli Night Mail"], {"SL": 340, "3A": 890, "2A": 1260}),
    ("India", "Jaipur", "JP", "Jodhpur", "JU", 5.2, [5.55, 17.4], ["Thar Sun Express"], {"CC": 610, "2S": 175}),
    ("India", "New Delhi", "NDLS", "Udaipur City", "UDZ", 12.1, [19.2], ["Lake Palace Express"], {"SL": 520, "3A": 1380, "2A": 1960, "1A": 3300}),
    ("India", "New Delhi", "NDLS", "Agra Cantt", "AGC", 1.9, [6.0, 8.1], ["Taj Gateway Express", "Yamuna Vande Rapid"], {"CC": 760, "EC": 1450}),
    ("India", "Mumbai Central", "MMCT", "Jaipur", "JP", 17.5, [18.4], ["Western Royal Express"], {"SL": 610, "3A": 1610, "2A": 2290}),
    ("India", "Bengaluru", "SBC", "Ernakulam (Kochi)", "ERS", 10.6, [6.1, 21.0], ["Malabar Coast Express", "Backwater Night Express"], {"SL": 420, "3A": 1090, "2A": 1540}),
    ("India", "Chennai Central", "MAS", "Ernakulam (Kochi)", "ERS", 11.4, [20.3], ["Spice Route Mail"], {"SL": 450, "3A": 1180, "2A": 1680}),
    ("India", "Ernakulam (Kochi)", "ERS", "Thiruvananthapuram", "TVC", 4.1, [6.4, 14.2], ["Kerala Coastline Express"], {"2S": 120, "CC": 520}),
    ("India", "Ernakulam (Kochi)", "ERS", "Alappuzha", "ALLP", 1.3, [7.15, 16.3], ["Vembanad Passenger"], {"2S": 45, "CC": 210}),
    ("India", "Mumbai CSMT", "CSMT", "Madgaon (Goa)", "MAO", 8.8, [5.25, 23.0], ["Konkan Sea Express"], {"CC": 1250, "3A": 1190, "2A": 1690}),
    ("India", "Howrah (Kolkata)", "HWH", "New Jalpaiguri (for Darjeeling)", "NJP", 7.8, [5.95, 20.1], ["Teesta Hills Express"], {"CC": 1420, "3A": 1090}),
    ("Switzerland", "Zurich HB", "ZRH", "Lucerne", "LUZ", 0.9, [7.0, 9.0, 12.0, 15.0, 18.0], ["SBB InterRegio (sample)"], {"2nd": 2400, "1st": 4100}),
    ("Switzerland", "Lucerne", "LUZ", "Interlaken Ost", "INT", 1.9, [8.05, 11.05, 14.05], ["Golden Pass Line (sample)"], {"2nd": 3300, "1st": 5600}),
    ("Switzerland", "Interlaken Ost", "INT", "Zermatt", "ZMT", 2.3, [8.3, 12.3, 15.3], ["Alpine Valley Rail (sample)"], {"2nd": 6100, "1st": 10400}),
    ("France/Switzerland", "Paris Gare de Lyon", "PLY", "Zurich HB", "ZRH", 4.1, [7.2, 13.2, 17.2], ["Lyria-style TGV (sample)"], {"2nd": 9500, "1st": 15800}),
    ("Italy", "Venice Santa Lucia", "VSL", "Rome Termini", "RMT", 3.9, [7.25, 11.25, 16.25], ["Frecciarossa-style (sample)"], {"Standard": 6800, "Business": 10500}),
    ("Italy", "Rome Termini", "RMT", "Florence SMN", "FSM", 1.6, [8.1, 12.1, 17.1], ["Frecciarossa-style (sample)"], {"Standard": 3900, "Business": 6100}),
    ("Malaysia", "Kuala Lumpur Sentral", "KLS", "Ipoh", "IPH", 2.5, [8.0, 13.3], ["ETS Electric (sample)"], {"Economy": 1400, "Business": 2600}),
    ("Vietnam", "Hanoi", "HAN", "Lao Cai (for Sapa)", "LCI", 8.2, [21.4], ["Sapa Night Sleeper (sample)"], {"Soft sleeper": 2600, "Deluxe cabin": 4800}),
]
DAYS_T = ["Daily", "Daily", "Daily", "Except Tue", "Mon, Wed, Fri"]


def trains() -> list[dict]:
    rows, nos = [], set()
    for country, fr, fc, to, tc, hours, deps, names, classes in TRAIN_ROUTES:
        for i, dep in enumerate(deps):
            name = names[i % len(names)]
            if country == "India":
                while (no := str(RNG.randint(90100, 99899))) in nos:
                    pass
            else:
                no = f"{tc}{RNG.randint(100, 999)}"
            nos.add(no)
            dur = hours + RNG.uniform(-0.2, 0.25)
            arr = dep + dur
            rows.append({
                "train_no": no, "train_name": name, "country": country,
                "from_station": fr, "from_code": fc, "to_station": to, "to_code": tc,
                "departure": _hhmm(dep), "arrival": _hhmm(arr) + (" (+1)" if arr >= 24 else ""),
                "duration": _dur(dur), "days_of_operation": RNG.choice(DAYS_T) if country == "India" else "Daily",
                "classes_and_fares_inr": " | ".join(f"{c}: ₹{f:,}" for c, f in classes.items()),
                "booking_note": "Book 60 days ahead in peak season" if country == "India" else "Swiss Travel Pass / Eurail valid where applicable",
                "note": NOTE,
            })
    # return journeys
    back = []
    for r in rows:
        if r["country"] == "India" or RNG.random() < 0.6:
            b = dict(r)
            b["from_station"], b["to_station"] = r["to_station"], r["from_station"]
            b["from_code"], b["to_code"] = r["to_code"], r["from_code"]
            dep = (int(r["departure"][:2]) + 7 + RNG.choice([0, 1, 2])) % 24 + RNG.choice([0, 0.25, 0.5])
            h, m = map(int, r["duration"].replace("h", "").replace("m", "").split())
            arr = dep + h + m / 60
            b["departure"], b["arrival"] = _hhmm(dep), _hhmm(arr) + (" (+1)" if arr >= 24 else "")
            b["train_no"] = str(int(r["train_no"]) + 1) if r["train_no"].isdigit() else r["train_no"][:-1] + str((int(r["train_no"][-1]) + 1) % 10)
            back.append(b)
    return rows + back


# ---------------------------------------------------------------- hotels
HOTEL_CITIES = {
    # city: (country, areas, base 4-star INR/night, used_in_packages)
    "Lucerne": ("Switzerland", ["Old Town", "Lakefront"], 17500, "PKG-EU-001, PKG-EU-002"),
    "Interlaken": ("Switzerland", ["Höheweg", "Interlaken Ost"], 16000, "PKG-EU-001"),
    "Zermatt": ("Switzerland", ["Bahnhofstrasse", "Winkelmatten"], 21000, "PKG-EU-001"),
    "Paris": ("France", ["Montparnasse", "Opéra", "La Défense"], 15500, "PKG-EU-002"),
    "Venice/Mestre": ("Italy", ["Mestre", "Cannaregio"], 11500, "PKG-EU-002"),
    "Rome": ("Italy", ["Termini", "Trastevere"], 13000, "PKG-EU-002"),
    "Athens": ("Greece", ["Plaka", "Syntagma"], 11000, "PKG-EU-003"),
    "Santorini": ("Greece", ["Oia", "Fira", "Imerovigli"], 19500, "PKG-EU-003"),
    "Dubai": ("UAE", ["Deira", "Bur Dubai", "Marina", "Downtown"], 8500, "PKG-ME-004, PKG-ME-005"),
    "Abu Dhabi": ("UAE", ["Corniche", "Yas Island"], 9000, "PKG-ME-005"),
    "Ubud (Bali)": ("Indonesia", ["Central Ubud", "Tegallalang"], 7800, "PKG-SA-006"),
    "Seminyak (Bali)": ("Indonesia", ["Seminyak", "Nusa Dua"], 8200, "PKG-SA-006"),
    "Phuket": ("Thailand", ["Patong", "Kata", "Karon"], 6800, "PKG-SA-007"),
    "Krabi": ("Thailand", ["Ao Nang", "Railay"], 6200, "PKG-SA-007"),
    "Singapore": ("Singapore", ["Bugis", "Orchard", "Sentosa"], 13500, "PKG-SA-008"),
    "Kuala Lumpur": ("Malaysia", ["Bukit Bintang", "KLCC"], 6500, "PKG-SA-008"),
    "Hanoi": ("Vietnam", ["Old Quarter", "Hoan Kiem"], 5200, "PKG-SA-009"),
    "Ha Long Bay": ("Vietnam", ["Cruise", "Bai Chay"], 9800, "PKG-SA-009"),
    "Ho Chi Minh City": ("Vietnam", ["District 1", "District 3"], 5600, "PKG-SA-009"),
    "Munnar (Kerala)": ("India", ["Chithirapuram", "Pallivasal"], 6200, "PKG-IN-010"),
    "Alleppey (Kerala)": ("India", ["Houseboat", "Punnamada"], 7500, "PKG-IN-010"),
    "Jaipur": ("India", ["C-Scheme", "Amer Road"], 6800, "PKG-IN-011"),
    "Udaipur": ("India", ["Lake Pichola", "Fateh Sagar"], 8200, "PKG-IN-011"),
    "Jodhpur": ("India", ["Ratanada", "Old City"], 6000, "PKG-IN-011"),
    "Havelock (Andaman)": ("India", ["Radhanagar", "Vijaynagar"], 7200, "PKG-IN-012"),
    "Port Blair (Andaman)": ("India", ["Aberdeen Bazaar", "Corbyn's Cove"], 5200, "PKG-IN-012"),
}
NAME_PARTS = (["Azure", "Lotus", "Summit", "Harbour", "Saffron", "Willow", "Coral", "Meridian", "Palm", "Cedar", "Monsoon", "Silverleaf", "Lumen", "Juniper", "Tidewater"],
              ["Grand", "Residency", "Retreat", "Suites", "Resort & Spa", "Boutique Hotel", "Inn", "Palace", "Villas", "House"])
ROOMS = {3: [("Standard Room", 1.0), ("Superior Room", 1.2)],
         4: [("Deluxe Room", 1.0), ("Premium View Room", 1.3), ("Family Room", 1.45)],
         5: [("Luxury Room", 1.0), ("Junior Suite", 1.6), ("Private Pool Villa", 2.4)]}
AMENITIES = ["Free Wi-Fi", "Pool", "Spa", "Gym", "Airport shuttle", "Kids club", "Indian restaurant", "Rooftop bar", "Beach access", "Mountain view", "Lake view", "Room service 24x7"]


def hotels() -> list[dict]:
    rows, names = [], set()
    for city, (country, areas, base, pkgs) in HOTEL_CITIES.items():
        for stars in (3, 4, 4, 5):
            while True:
                name = f"{RNG.choice(NAME_PARTS[0])} {RNG.choice(NAME_PARTS[1])} {city.split(' (')[0].split('/')[0]}"
                if name not in names:
                    names.add(name)
                    break
            mult = {3: 0.6, 4: 1.0, 5: 1.9}[stars] * RNG.uniform(0.9, 1.15)
            hotel_id = f"HTL-{len(names):03d}"
            area = RNG.choice(areas)
            ams = ", ".join(sorted(RNG.sample(AMENITIES, 4 + stars - 3)))
            rating = round(min(4.9, RNG.uniform(3.6, 4.2) + (stars - 3) * 0.25), 1)
            ptype = ("Resort" if "Resort" in name else "Boutique hotel" if "Boutique" in name else
                     "Heritage hotel" if "Palace" in name else "Villa resort" if "Villas" in name else "Hotel")
            for room, rmult in ROOMS[stars]:
                rows.append({
                    "hotel_id": hotel_id, "hotel_name": name, "property_type": ptype,
                    "city": city, "country": country, "area": area,
                    "stars": stars, "guest_rating": rating, "room_type": room,
                    "price_per_night_inr": int(round(base * mult * rmult / 100) * 100),
                    "max_guests": 4 if "Family" in room or "Villa" in room else 3 if "Suite" in room else 2,
                    "breakfast_included": "Yes" if stars >= 4 or RNG.random() < 0.5 else "No",
                    "amenities": ams,
                    "check_in": "15:00" if country != "India" else "14:00", "check_out": "11:00" if country != "India" else "12:00",
                    "free_cancellation": RNG.choice(["Up to 7 days before", "Up to 3 days before", "Non-refundable rate"]),
                    "used_in_packages": pkgs if stars == 4 else "",
                    "booking": "Request via travel consultant (availability confirmed at booking)",
                    "note": NOTE,
                })
    return rows


# ---------------------------------------------------------------- other stays
# city -> [(property_type, name, area, rooms [(room, INR/night, max guests)], rating, amenities, breakfast)]
OTHER_STAYS = {
    "Udaipur": [("Homestay", "Haveli Courtyard Homestay", "Old City", [("Private room, attached bath", 2800, 2), ("Family room", 4200, 4)], 4.6, "Home-cooked meals, Rooftop lake view, Free Wi-Fi", "Yes"),
                ("Farmstay", "Aravalli Mango Orchard Farmstay", "Badi village", [("Garden cottage", 5200, 3), ("Luxury tent", 6400, 2)], 4.5, "Organic farm tour, Bonfire, Village walk, Pool", "Yes"),
                ("Guesthouse", "Gangaur Ghat Guesthouse", "Lake Pichola", [("Double room", 1900, 2)], 4.1, "Lake view, Free Wi-Fi", "No")],
    "Jaipur": [("Homestay", "Pink Lane Family Homestay", "C-Scheme", [("Private room, attached bath", 2400, 2), ("Family room", 3600, 4)], 4.5, "Home-cooked meals, Cooking class, Free Wi-Fi", "Yes"),
               ("Farmstay", "Amer Hills Farmhouse", "Amer Road", [("Farmhouse room", 4800, 3), ("Entire farmhouse (4 bedrooms)", 18500, 10)], 4.4, "Private lawn, Pool, Bonfire, Camel cart ride", "Yes"),
               ("Hostel", "Hawa Backpackers Hostel", "MI Road", [("Bed in 6-bed dorm", 650, 1), ("Private room", 1800, 2)], 4.3, "Common kitchen, Rooftop café, City walks", "No")],
    "Jodhpur": [("Homestay", "Blue City Haveli Homestay", "Old City", [("Private room, attached bath", 2200, 2)], 4.6, "Fort view terrace, Home-cooked meals", "Yes")],
    "Munnar (Kerala)": [("Homestay", "Tea Valley Plantation Homestay", "Chithirapuram", [("Valley-view room", 3200, 2), ("Family room", 4500, 4)], 4.7, "Plantation walk, Home-cooked Kerala meals", "Yes"),
                        ("Farmstay", "Cardamom Hills Farmstay", "Pallivasal", [("Wooden cottage", 4600, 3)], 4.5, "Spice farm tour, Bonfire, Trekking", "Yes")],
    "Alleppey (Kerala)": [("Houseboat", "Vembanad Premium Houseboat", "Punnamada", [("1-bedroom houseboat (day cruise + night)", 9500, 2), ("2-bedroom houseboat", 15800, 4)], 4.6, "All meals on board, AC bedrooms, Backwater cruise", "Yes"),
                          ("Homestay", "Paddy Fields Homestay", "Kainakary", [("Private room", 2600, 2)], 4.4, "Canoe ride, Home-cooked meals", "Yes")],
    "Havelock (Andaman)": [("Guesthouse", "Radhanagar Beach Huts", "Radhanagar", [("Beach hut", 3400, 2)], 4.2, "Beach access, Scuba desk", "No")],
    "Ubud (Bali)": [("Villa", "Tegallalang Jungle Pool Villa", "Tegallalang", [("2-bedroom private pool villa", 21000, 4)], 4.8, "Private pool, Butler, Rice-terrace view", "Yes"),
                    ("Homestay", "Ubud Family Compound Homestay", "Central Ubud", [("Garden room", 2900, 2)], 4.6, "Balinese breakfast, Yoga mornings", "Yes")],
    "Seminyak (Bali)": [("Villa", "Seminyak Sunset Villas", "Seminyak", [("1-bedroom pool villa", 14500, 2), ("3-bedroom pool villa", 32000, 6)], 4.7, "Private pool, Daily housekeeping, Beach shuttle", "Yes")],
    "Phuket": [("Villa", "Kata Cliff Pool Villa", "Kata", [("3-bedroom sea-view villa", 29500, 6)], 4.6, "Private pool, Chef on request, Sea view", "No"),
               ("Hostel", "Patong Social Hostel", "Patong", [("Bed in 8-bed dorm", 900, 1), ("Private room", 2600, 2)], 4.2, "Pool, Bar, Tours desk", "No")],
    "Santorini": [("Villa", "Oia Caldera Cave Villa", "Oia", [("Cave suite with plunge pool", 38000, 2)], 4.8, "Caldera view, Plunge pool, Breakfast on terrace", "Yes")],
    "Interlaken": [("Guesthouse", "Jungfrau Chalet Guesthouse", "Interlaken Ost", [("Double room, shared bath", 9200, 2), ("Family room", 14800, 4)], 4.4, "Mountain view, Shared kitchen", "Yes")],
    "Zermatt": [("Guesthouse", "Matterhorn View Pension", "Winkelmatten", [("Double room", 12500, 2)], 4.5, "Matterhorn view, Ski storage", "Yes")],
    "Paris": [("Hostel", "Montmartre Loft Hostel", "Montmartre", [("Bed in 6-bed dorm", 3200, 1), ("Private room", 9800, 2)], 4.1, "Free Wi-Fi, Café, Walking tours", "No"),
              ("Service apartment", "Opéra City Apartments", "Opéra", [("1-bedroom apartment", 17500, 3), ("2-bedroom apartment", 26000, 5)], 4.3, "Kitchen, Washing machine, Free Wi-Fi", "No")],
    "Rome": [("Guesthouse", "Trastevere Bed & Breakfast", "Trastevere", [("Double room", 8600, 2)], 4.5, "Italian breakfast, Free Wi-Fi", "Yes"),
             ("Hostel", "Termini Travellers Hostel", "Termini", [("Bed in 6-bed dorm", 2700, 1)], 4.0, "Free Wi-Fi, Lockers", "No")],
    "Athens": [("Guesthouse", "Plaka Rooftop Guesthouse", "Plaka", [("Double room, Acropolis view", 7800, 2)], 4.4, "Rooftop terrace, Free Wi-Fi", "Yes")],
    "Dubai": [("Service apartment", "Marina Bay Serviced Apartments", "Marina", [("1-bedroom apartment", 11500, 3), ("2-bedroom apartment", 17800, 5)], 4.3, "Kitchen, Pool, Gym, Metro nearby", "No"),
              ("Hostel", "Deira Creek Hostel", "Deira", [("Bed in 6-bed dorm", 1700, 1)], 3.9, "Free Wi-Fi, Common lounge", "No")],
    "Singapore": [("Service apartment", "Orchard Residences", "Orchard", [("Studio apartment", 13800, 2), ("2-bedroom apartment", 24500, 5)], 4.4, "Kitchen, Pool, Gym", "No"),
                  ("Hostel", "Bugis Capsule Hostel", "Bugis", [("Capsule bed", 2600, 1)], 4.1, "Free Wi-Fi, Lockers, Breakfast", "Yes")],
    "Kuala Lumpur": [("Service apartment", "KLCC Skyline Suites", "KLCC", [("1-bedroom apartment", 6900, 3)], 4.3, "Infinity pool, Kitchen, Twin Towers view", "No")],
    "Hanoi": [("Hostel", "Old Quarter Lantern Hostel", "Old Quarter", [("Bed in 8-bed dorm", 600, 1), ("Private room", 2100, 2)], 4.4, "Free breakfast, Street-food tours", "Yes"),
              ("Homestay", "Hoan Kiem Family Homestay", "Hoan Kiem", [("Private room", 2300, 2)], 4.6, "Home-cooked dinner, Free bikes", "Yes")],
}


def other_stays(start_id: int) -> list[dict]:
    """Homestays, farmstays, guesthouses, hostels, villas, houseboats and service apartments."""
    rows, n = [], start_id
    for city, stays in OTHER_STAYS.items():
        country = HOTEL_CITIES[city][0]
        for ptype, name, area, rooms, rating, amenities, breakfast in stays:
            n += 1
            for room, price, guests in rooms:
                rows.append({
                    "hotel_id": f"HTL-{n:03d}", "hotel_name": name, "property_type": ptype,
                    "city": city, "country": country, "area": area, "stars": "", "guest_rating": rating,
                    "room_type": room, "price_per_night_inr": price, "max_guests": guests,
                    "breakfast_included": breakfast, "amenities": amenities,
                    "check_in": "14:00" if country == "India" else "15:00", "check_out": "11:00",
                    "free_cancellation": RNG.choice(["Up to 7 days before", "Up to 3 days before", "Non-refundable rate"]),
                    "used_in_packages": "",
                    "booking": "Request via travel consultant (availability confirmed at booking)",
                    "note": NOTE,
                })
    return rows


# ---------------------------------------------------------------- buses
BUS_ROUTES = [
    # from, boarding, to, drop, hours, departures, base fare
    ("Delhi", "Kashmere Gate ISBT", "Jaipur", "Sindhi Camp", 5.5, [6.5, 14.0, 23.0], 750),
    ("Delhi", "Anand Vihar ISBT", "Agra", "Idgah Bus Stand", 4.0, [6.0, 15.0], 520),
    ("Delhi", "Majnu Ka Tilla", "Manali", "Manali Mall Road", 13.5, [17.5, 19.0], 1450),
    ("Delhi", "Kashmere Gate ISBT", "Udaipur", "Udiapole", 14.0, [18.0], 1350),
    ("Jaipur", "Sindhi Camp", "Udaipur", "Udiapole", 7.0, [7.0, 22.5], 680),
    ("Jaipur", "Sindhi Camp", "Jodhpur", "Paota Circle", 6.0, [8.0, 23.0], 560),
    ("Udaipur", "Udiapole", "Jodhpur", "Paota Circle", 5.5, [8.5, 15.0], 520),
    ("Bengaluru", "Majestic (Kempegowda)", "Kochi", "Vyttila Hub", 10.5, [20.0, 21.5], 1150),
    ("Bengaluru", "Madiwala", "Munnar", "Munnar Town", 12.0, [19.5], 1250),
    ("Bengaluru", "Majestic (Kempegowda)", "Goa", "Panaji KTC", 11.0, [19.0, 21.0], 1200),
    ("Kochi", "Vyttila Hub", "Munnar", "Munnar Town", 4.5, [6.0, 10.0, 14.0], 260),
    ("Kochi", "Vyttila Hub", "Alleppey", "Alappuzha KSRTC", 1.5, [7.0, 9.0, 12.0, 16.0], 110),
    ("Chennai", "Koyambedu CMBT", "Kochi", "Vyttila Hub", 12.0, [19.0], 1100),
    ("Mumbai", "Dadar East", "Goa", "Mapusa", 12.0, [18.0, 20.0], 1150),
    ("Mumbai", "Borivali", "Udaipur", "Udiapole", 14.5, [16.0], 1400),
]
BUS_OPERATORS = {  # operators by region, so a Kerala operator never runs Delhi-Manali
    "north": ["RoyalRoute Travels", "Himalayan Volvo Lines", "GreenLine Coaches"],
    "rajasthan": ["RoyalRoute Travels", "Desert Wind Travels"],
    "south": ["Kerala Konnect", "GreenLine Coaches"],
    "west": ["Konkan Star Travels", "GreenLine Coaches"],
}
BUS_REGION = {"Delhi": "north", "Manali": "north", "Agra": "north", "Jaipur": "rajasthan", "Udaipur": "rajasthan",
              "Jodhpur": "rajasthan", "Bengaluru": "south", "Kochi": "south", "Munnar": "south", "Alleppey": "south",
              "Chennai": "south", "Mumbai": "west", "Goa": "west"}
BUS_TYPES = [("AC Sleeper (2+1)", 1.25, "Blanket, Charging point, Water bottle, Reading light"),
             ("Volvo AC Semi-Sleeper (2+2)", 1.0, "Charging point, Water bottle"),
             ("Non-AC Seater (2+2)", 0.55, "")]


def buses() -> list[dict]:
    rows, n = [], 0
    for fr, board, to, drop, hours, deps, fare in BUS_ROUTES:
        for direction in (0, 1):
            a, ab, b, bb = (fr, board, to, drop) if direction == 0 else (to, drop, fr, board)
            for dep in deps:
                n += 1
                btype, mult, amen = RNG.choice(BUS_TYPES if hours >= 6 else BUS_TYPES[1:])
                dur = hours + RNG.uniform(-0.3, 0.5)
                d = (dep + (RNG.choice([0, 1, 2]) if direction else 0)) % 24
                arr = d + dur
                rows.append({
                    "bus_id": f"BUS-{n:03d}", "operator": RNG.choice(BUS_OPERATORS[BUS_REGION.get(fr, "north")]), "bus_type": btype,
                    "from_city": a, "boarding_point": ab, "to_city": b, "drop_point": bb,
                    "departure": _hhmm(d), "arrival": _hhmm(arr) + (" (+1)" if arr >= 24 else ""),
                    "duration": _dur(dur), "days_of_operation": "Daily",
                    "fare_inr": int(round(fare * mult * RNG.uniform(0.92, 1.12) / 10) * 10),
                    "amenities": amen, "seats_note": "Seat availability confirmed at booking", "note": NOTE,
                })
    rows.sort(key=lambda r: (r["from_city"], r["to_city"], r["departure"]))
    return rows


# ---------------------------------------------------------------- domestic city-to-city
# Separate RNG so adding these never changes the rows generated above.
DRNG = random.Random(11)
METROS = {"Delhi": "DEL", "Mumbai": "BOM", "Bengaluru": "BLR", "Hyderabad": "HYD", "Chennai": "MAA", "Kolkata": "CCU"}
# block time in hours between metro pairs (both directions)
METRO_HOURS = {
    ("Delhi", "Mumbai"): 2.2, ("Delhi", "Bengaluru"): 2.8, ("Delhi", "Hyderabad"): 2.2, ("Delhi", "Chennai"): 2.8,
    ("Delhi", "Kolkata"): 2.2, ("Mumbai", "Bengaluru"): 1.7, ("Mumbai", "Hyderabad"): 1.4, ("Mumbai", "Chennai"): 1.9,
    ("Mumbai", "Kolkata"): 2.6, ("Bengaluru", "Hyderabad"): 1.2, ("Bengaluru", "Chennai"): 1.0, ("Bengaluru", "Kolkata"): 2.5,
    ("Hyderabad", "Chennai"): 1.2, ("Hyderabad", "Kolkata"): 2.1, ("Chennai", "Kolkata"): 2.2,
}
DOMESTIC_DEPS = [5.5, 6.75, 8.25, 10.0, 12.5, 15.25, 17.75, 19.5, 21.25, 22.75]


def domestic_flights(used: set[str]) -> list[dict]:
    """Metro-to-metro flights both ways (15 pairs), 3-4 per direction."""
    rows = []
    for (a, b), hours in METRO_HOURS.items():
        for origin, dest in ((a, b), (b, a)):
            for dep in sorted(DRNG.sample(DOMESTIC_DEPS, DRNG.choice([3, 4]))):
                airline, code = DRNG.choice(AIRLINES["d"])
                stops = 0 if DRNG.random() < 0.85 else 1
                via = "" if not stops else next(c for c in ("Hyderabad", "Mumbai", "Delhi") if c not in (origin, dest))
                dur = hours + (2.0 + DRNG.uniform(0, 1.5) if stops else 0) + DRNG.uniform(-0.15, 0.2)
                arr = dep + dur
                while (no := f"{code} {DRNG.randint(100, 999)}") in used:
                    pass
                used.add(no)
                fare = int(round((2600 + 1500 * hours) * (1 + DRNG.uniform(-0.15, 0.25)) * (0.92 if stops else 1) / 100) * 100)
                rows.append({
                    "flight_no": no, "airline": airline, "origin_city": origin, "origin_code": METROS[origin],
                    "destination_city": dest, "destination_code": METROS[dest], "destination_country": "India",
                    "departure_local": _hhmm(dep), "arrival_local": _hhmm(arr) + (" (+1)" if arr >= 24 else ""),
                    "duration": _dur(dur), "stops": stops, "via": via, "days_of_operation": DRNG.choice(DAYS_PATTERNS),
                    "economy_fare_inr": fare, "business_fare_inr": "", "checkin_baggage": "15 kg",
                    "valid_from": VALID[0], "valid_to": VALID[1], "note": NOTE,
                })
    return rows


STATIONS = {"Delhi": ("New Delhi", "NDLS"), "Mumbai": ("Mumbai Central", "MMCT"), "Bengaluru": ("KSR Bengaluru", "SBC"),
            "Hyderabad": ("Hyderabad (Secunderabad)", "SC"), "Chennai": ("Chennai Central", "MAS"), "Kolkata": ("Howrah (Kolkata)", "HWH")}
# corridor: (hours, departures, train names)
METRO_TRAINS = {
    ("Delhi", "Mumbai"): (15.8, [16.6, 17.2], ["Western Capital Rajdhani-style", "Golden Coast Express"]),
    ("Delhi", "Kolkata"): (17.2, [16.9, 6.25], ["Eastern Capital Rajdhani-style", "Ganga Plains Mail"]),
    ("Delhi", "Chennai"): (28.5, [15.9], ["Grand Southern Express"]),
    ("Delhi", "Bengaluru"): (33.5, [20.8], ["Deccan Capital Express"]),
    ("Delhi", "Hyderabad"): (22.5, [15.9, 6.9], ["Charminar Capital Express", "Telangana Link Express"]),
    ("Mumbai", "Bengaluru"): (23.5, [20.6], ["Udyan-style Garden City Express"]),
    ("Mumbai", "Chennai"): (22.8, [12.7], ["Coromandel West Mail"]),
    ("Mumbai", "Hyderabad"): (14.5, [21.75], ["Hussain Sagar-style Night Express"]),
    ("Bengaluru", "Chennai"): (5.0, [6.0, 14.5], ["Shatabdi-style Garden Chair Car", "Brindavan-style Express"]),
    ("Bengaluru", "Hyderabad"): (11.2, [19.8], ["Kacheguda Night Express"]),
    ("Hyderabad", "Chennai"): (12.5, [18.3], ["Charminar-style Coastal Express"]),
    ("Chennai", "Kolkata"): (27.5, [8.75], ["Coromandel East Express"]),
    ("Mumbai", "Kolkata"): (31.5, [21.1], ["Gitanjali-style Express"]),
}


def _train_fares(hours: float) -> dict:
    if hours <= 6:
        return {"CC": int(round((450 + 160 * hours) / 10) * 10), "EC": int(round((900 + 320 * hours) / 10) * 10)}
    sl = int(round((150 + 28 * hours) / 10) * 10)
    return {"SL": sl, "3A": int(round(sl * 2.6 / 10) * 10), "2A": int(round(sl * 3.7 / 10) * 10), "1A": int(round(sl * 6.2 / 10) * 10)}


def domestic_trains(nos: set[str]) -> list[dict]:
    rows = []
    for (a, b), (hours, deps, names) in METRO_TRAINS.items():
        for direction, (fr, to) in enumerate(((a, b), (b, a))):
            for i, dep in enumerate(deps):
                dep = (dep + (DRNG.choice([0.5, 1.0, 1.5]) if direction else 0)) % 24
                while (no := str(DRNG.randint(90100, 99899))) in nos:
                    pass
                nos.add(no)
                dur = hours + DRNG.uniform(-0.3, 0.3)
                arr = dep + dur
                plus = " (+2)" if arr >= 48 else " (+1)" if arr >= 24 else ""
                rows.append({
                    "train_no": no, "train_name": names[i % len(names)], "country": "India",
                    "from_station": STATIONS[fr][0], "from_code": STATIONS[fr][1], "to_station": STATIONS[to][0], "to_code": STATIONS[to][1],
                    "departure": _hhmm(dep), "arrival": _hhmm(arr) + plus, "duration": _dur(dur),
                    "days_of_operation": DRNG.choice(DAYS_T),
                    "classes_and_fares_inr": " | ".join(f"{c}: ₹{f:,}" for c, f in _train_fares(hours).items()),
                    "booking_note": "Book 60 days ahead in peak season", "note": NOTE,
                })
    return rows


METRO_BUSES = [  # from, boarding, to, drop, hours, departures, base fare
    ("Bengaluru", "Majestic (Kempegowda)", "Chennai", "Koyambedu CMBT", 6.5, [7.0, 22.0, 23.0], 650),
    ("Bengaluru", "Madiwala", "Hyderabad", "Ameerpet", 10.5, [20.0, 21.5], 1150),
    ("Hyderabad", "Ameerpet", "Chennai", "Koyambedu CMBT", 11.5, [19.0], 1100),
    ("Mumbai", "Dadar East", "Hyderabad", "Ameerpet", 13.5, [17.0], 1300),
]


def domestic_buses(start: int) -> list[dict]:
    rows, n = [], start
    for fr, board, to, drop, hours, deps, fare in METRO_BUSES:
        for direction in (0, 1):
            a, ab, b, bb = (fr, board, to, drop) if direction == 0 else (to, drop, fr, board)
            for dep in deps:
                n += 1
                btype, mult, amen = DRNG.choice(BUS_TYPES if hours >= 6 else BUS_TYPES[1:])
                dur = hours + DRNG.uniform(-0.3, 0.5)
                arr = dep + dur
                rows.append({
                    "bus_id": f"BUS-{n:03d}", "operator": DRNG.choice(BUS_OPERATORS["south" if "Mumbai" not in (a, b) else "west"]),
                    "bus_type": btype, "from_city": a, "boarding_point": ab, "to_city": b, "drop_point": bb,
                    "departure": _hhmm(dep), "arrival": _hhmm(arr) + (" (+1)" if arr >= 24 else ""), "duration": _dur(dur),
                    "days_of_operation": "Daily", "fare_inr": int(round(fare * mult * DRNG.uniform(0.92, 1.12) / 10) * 10),
                    "amenities": amen, "seats_note": "Seat availability confirmed at booking", "note": NOTE,
                })
    return rows


def write(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"  {path.relative_to(get_settings().data_dir.resolve().parent)}: {len(rows)} rows")


def main():
    d = get_settings().data_dir.resolve()
    print("Writing SAMPLE schedule and stay data:")
    fl, tr = flights(), trains()
    h = hotels()
    stays = h + other_stays(len({r["hotel_id"] for r in h}))
    bs = buses()
    # Domestic metro-to-metro routes, appended (own RNG, so the rows above don't change).
    fl += domestic_flights({r["flight_no"] for r in fl})
    tr += domestic_trains({r["train_no"] for r in tr})
    bs += domestic_buses(len(bs))
    write(d / "flights" / "flight_schedules.csv", fl)
    write(d / "trains" / "train_schedules.csv", tr)
    write(d / "hotels" / "hotels.csv", stays)
    write(d / "buses" / "bus_schedules.csv", bs)


if __name__ == "__main__":
    main()
