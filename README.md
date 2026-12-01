# Uniform Shop: Planogram + POS (Flask)

Shelf allocation (bounded knapsack DP) with stockroom, POS, receipts, per-item IGP, and daily/weekly reports.

## Setup
```bash
python -m venv venv
venv\Scripts\activate        # Windows  (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env       # macOS/Linux: cp .env.example .env
```
**MySQL:** create the database, then put your password in `.env` (`DATABASE_URL`).
```sql
CREATE DATABASE uniform_shop CHARACTER SET utf8mb4;
```
If `DATABASE_URL` is unset, the app uses a local SQLite file so you can try it right away.

```bash
flask --app run init-db      # create tables + starter data (add --reset to wipe and reseed)
flask --app run run          # or: python run.py  → http://127.0.0.1:5000
```

## Structure
```
run.py  config.py  requirements.txt  .env.example
app/
  __init__.py        app factory
  models.py          Section, Item, Delivery, Sale, SaleItem, Setting
  services.py        cart totals + create_sale (IGP, shelf deduction)
  seed.py            `init-db` command and starter data
  algorithms/allocation.py   dp_allocate, greedy_allocate, equal_split_allocate (pure Python, unit-testable)
  routes/            dashboard, inventory (stockroom, items, settings), planogram, pos (+receipt), reports (+PDF)
  templates/  static/css/
```

## Notes
- IGP is a peso amount per piece, set on each item (Items & Pricing tab) and added on top of the price. Old sales keep the tax they were charged.
- Planogram value score = units sold in the last 30 days + 1. Change `_items_for()` in `routes/planogram.py` to add margin or other factors.
- The Planogram tab is one pigeonhole cabinet for all items. Its total capacity and cubbies per row are editable, and Generate plans every item at once.
- PDF export uses ReportLab, so amounts print as "PHP" (its default font has no ₱ glyph).

## Updates (green CvSU redesign)
- New green and gold theme, with the CvSU logo at the top left of every page (`app/static/img/cvsu-logo.png`).
- Every product now has all sizes from the posted price list: XS to 6XL. Slacks, jogging pants and the NSTP shirt stop at 5XL because the list has no 6XL price.
- Boys Slacks and Girls Slacks are separate, and PE Jogging Pants and NSTP Shirt were added.
- The Delivery / Stockroom tab shows a photo for each product. Use "Change photo" on a card to replace it.
- Admin section on the Delivery / Stockroom tab: "Add new merchandise" creates a new product with a photo, sizes, price and starting stock.

### Updating an existing database
- Keep your data (sales history, stock): `flask --app run upgrade-catalog`. New sizes start at 0 stock.
- Start fresh with demo data: `flask --app run init-db --reset`. This deletes everything.
