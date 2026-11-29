from datetime import datetime, timedelta
import click
from . import db
from .models import Item, Section, set_setting
from .services import create_sale

SHELF_CAPACITY = 120  # pcs per section (editable on the Planogram tab)

# Price list posted at the CvSU Imus uniform counter (PHP). One price per size, XS upward.
# Sizes with no price on the posted list (6XL slacks / jogging pants / NSTP shirt) are not created.
CATALOG = [
    {"name": "Boys Polo", "image": "img/products/boys-polo.jpg",
     "prices": [345, 345, 345, 345, 365, 380, 400, 420, 440, 455]},
    {"name": "Girls Blouse", "image": "img/products/girls-blouse.jpg",
     "prices": [305, 305, 305, 305, 320, 330, 345, 360, 370, 380]},
    {"name": "Boys Slacks", "image": "img/products/boys-slacks.jpg",
     "prices": [350, 370, 390, 405, 430, 445, 465, 480, 500]},
    {"name": "Girls Slacks", "image": "img/products/girls-slacks.jpg",
     "prices": [350, 370, 390, 405, 430, 445, 465, 480, 500]},
    {"name": "PE Shirt", "image": "img/products/pe-shirt.jpg",
     "prices": [410, 420, 430, 440, 450, 460, 470, 480, 490, 500]},
    {"name": "PE Jogging Pants", "image": "img/products/pe-jogging-pants.jpg",
     "prices": [400, 460, 470, 480, 500, 510, 520, 530, 540]},
    {"name": "NSTP Shirt", "image": "img/products/nstp-shirt.jpg",
     "prices": [310, 320, 330, 340, 350, 360, 450, 460, 470]},
]
SIZE_ORDER = ["XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL", "6XL"]

# size: (min on shelf, max on shelf, starting stockroom, starting shelf) used for demo data
SIZE_DEFAULTS = {
    "XS": (2, 15, 15, 10), "S": (3, 25, 30, 13), "M": (3, 25, 35, 14), "L": (3, 25, 28, 12),
    "XL": (3, 25, 20, 10), "2XL": (2, 15, 12, 9), "3XL": (1, 10, 8, 8), "4XL": (1, 10, 6, 8),
    "5XL": (1, 10, 5, 8), "6XL": (1, 10, 4, 8),
}
LOW_DEMO = {("Boys Polo", "M"): 4, ("Boys Slacks", "L"): 5}  # a couple of low-stock items for the demo

DEMO_SALES = [("Ana Reyes", "M", 2, 1), ("Ben Cruz", "M", 1, 2), ("Cara Lim", "S", 1, 2),
              ("Dan Uy", "M", 3, 3), ("Eli Tan", "L", 1, 5), ("Fay Go", "M", 2, 0)]  # name, size, qty, days ago


def sync_catalog(with_stock):
    """Create any missing sections/sizes and set prices + photos from CATALOG.

    Existing stock, shelf counts and sales history are never touched.
    with_stock=True fills brand-new items with demo stock; False leaves them at 0.
    """
    old = Section.query.filter_by(name="Pants / Skirt").first()
    if old and not Section.query.filter_by(name="Boys Slacks").first():
        old.name = "Boys Slacks"  # the old section only ever held slacks; keeps its history
    added = 0
    for spec in CATALOG:
        sec = Section.query.filter_by(name=spec["name"]).first()
        if not sec:
            sec = Section(name=spec["name"], capacity=SHELF_CAPACITY)
            db.session.add(sec)
        sec.capacity = max(sec.capacity or 0, SHELF_CAPACITY)
        if not sec.image:
            sec.image = spec["image"]
        existing = {i.size.upper(): i for i in sec.items}
        for size, price in zip(SIZE_ORDER, spec["prices"]):
            item = existing.get(size)
            if item:
                item.price = price
                continue
            mn, mx, stock, shelf = SIZE_DEFAULTS[size]
            if with_stock:
                shelf = LOW_DEMO.get((spec["name"], size), shelf)
            sec.items.append(Item(size=size, price=price, min_qty=mn, max_qty=mx,
                                  stockroom_qty=stock if with_stock else 0,
                                  shelf_qty=shelf if with_stock else 0))
            added += 1
    db.session.commit()
    return added


def register_cli(app):
    @app.cli.command("init-db")
    @click.option("--reset", is_flag=True, help="Drop all tables first.")
    def init_db(reset):
        """Create tables and load starter data (flask --app run init-db)."""
        if reset:
            db.drop_all()
        db.create_all()
        if Section.query.count():
            click.echo("Tables ready. Data already exists, so nothing was seeded. "
                       "Use 'upgrade-catalog' to add the new sizes and products without losing data.")
            return
        sync_catalog(with_stock=True)
        set_setting("tax_rate", 12)
        set_setting("low_stock_threshold", 8)
        db.session.commit()
        polo = {i.size: i for i in Section.query.filter_by(name="Boys Polo").one().items}
        for student, size, qty, days in DEMO_SALES:
            polo[size].shelf_qty += qty  # keep demo shelf numbers unchanged after the sale
            create_sale(student, {str(polo[size].id): qty}, datetime.now() - timedelta(days=days))
        click.echo("Database ready with starter data.")

    @app.cli.command("upgrade-catalog")
    def upgrade_catalog():
        """Keep existing data; add all sizes, split slacks, jogging pants, NSTP, photos and the posted prices."""
        db.create_all()
        added = sync_catalog(with_stock=False)
        click.echo(f"Catalog updated. {added} new size(s) added with 0 stock; prices and photos set.")
