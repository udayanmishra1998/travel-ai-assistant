# Travel data pack (SAMPLE)

SAMPLE DATA for development/testing. Fictional company; prices, dates and rules are illustrative and must be replaced with real data.

Drop the `data/` folder into the repo root. Structure and priority:

| Folder | Contents | Priority |
|---|---|---|
| data/packages/ | packages_master.csv/.xlsx (12 packages, one row each) + one PDF per package | Must have |
| data/itineraries/ | Day-by-day DOCX per package | Must have |
| data/faqs/ | FAQ as TXT, DOCX and PDF | Must have |
| data/visa/ | Visa requirements by destination (DOCX, PDF, CSV) | Must have |
| data/brochures/ | 2027 catalogue PDF | Good to have |
| data/destinations/ | Destination guides (DOCX) + web_links.txt | Good to have |
| data/policies/ | T&C, cancellation, refund, payment (PDF) | Good to have |
| data/promotions/ | Offers (XLSX, PDF) | Good to have |
| data/flights/ | Flights and transport per package (XLSX) | Optional |
| data/media/ | Placeholder hero images + media_manifest.csv (image_url column to fill) | Optional |

Key join field: `package_id` (e.g. PKG-EU-001) is used in every package-related file.
Prices are INR per person on twin sharing; departure dates are in 2027.
All data is fictional. Visa rules in particular must be verified against official sources before real use.

## Generated sample data (added by the project)
Created by `backend/app/synth_data.py` (`.venv/bin/python -m app.synth_data`). All operators, trains and hotels are fictional.

| File | Contents |
|---|---|
| `flights/flight_schedules.csv` | 334 flights: 226 from Delhi, Mumbai, Bengaluru, Hyderabad, Chennai, Kolkata to every package destination, plus 108 domestic flights both ways between those six metros (all 15 pairs): times, duration, stops, days, economy/business fares, baggage |
| `trains/train_schedules.csv` | 113 journeys (79 holiday routes + 34 metro-to-metro, e.g. Delhi–Hyderabad, Bengaluru–Chennai): Rajasthan, Kerala, Agra, Goa, Darjeeling (India) plus Swiss, Paris–Zurich, Italian, Malaysian and Vietnamese routes, with class-wise fares |
| `hotels/hotels.csv` | 333 room rates across 26 package cities. `property_type`: Hotel, Resort, Boutique / Heritage hotel, Villa resort (104 properties) plus Homestay, Guesthouse, Farmstay, Hostel, Villa, Service apartment and Houseboat (32 properties). Stars (hotels only), area, rating, room type, price per night, guests, breakfast, cancellation, amenities |
| `media/photos/` | 40 destination photos (one per place, 1280 px, 11 MB) from Wikimedia Commons; `photos.json` has author, licence and source page for each. Licences: CC BY-SA, CC BY, CC0, public domain. Attribution is shown in the UI; keep it if you reuse them. Downloaded with `backend/app/fetch_photos.py` |
| `buses/bus_schedules.csv` | 74 bus services both ways on 19 routes, incl. Bengaluru–Chennai/Hyderabad, Hyderabad–Chennai, Mumbai–Hyderabad (Rajasthan, Delhi–Manali/Agra, Kerala, Bengaluru/Mumbai–Goa, Mumbai–Udaipur): operator, bus type, boarding and drop points, times, fare, amenities |
