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
