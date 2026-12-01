from datetime import datetime
from decimal import Decimal
from . import db
from .models import Item, Sale, SaleItem, money


def build_cart(cart):
    """cart = {item_id(str): qty}. Each item carries its own IGP (a peso amount per piece)."""
    lines, subtotal, igp = [], Decimal(0), Decimal(0)
    for item_id, qty in cart.items():
        item = db.session.get(Item, int(item_id))
        if not item or qty <= 0:
            continue
        sub = money(item.price * qty)
        line_igp = money(item.igp * qty)
        lines.append({"item": item, "qty": qty, "subtotal": sub, "igp": line_igp, "total": sub + line_igp})
        subtotal += sub
        igp += line_igp
    return {"lines": lines, "subtotal": subtotal, "igp": igp, "total": subtotal + igp}


def create_sale(student, cart, when=None):
    data = build_cart(cart)
    if not data["lines"]:
        raise ValueError("The cart is empty.")
    for line in data["lines"]:
        if line["qty"] > line["item"].shelf_qty:
            raise ValueError(f"Only {line['item'].shelf_qty} pcs of {line['item'].name} on the shelf.")
    # Sale.tax_rate is a leftover column from the old percentage tax; it is always 0 now.
    sale = Sale(student_name=student, created_at=when or datetime.now(), subtotal=data["subtotal"],
                tax_rate=0, tax_total=data["igp"], total=data["total"])
    for line in data["lines"]:
        item = line["item"]
        sale.items.append(SaleItem(item_id=item.id, item_name=item.name, qty=line["qty"],
                                   unit_price=item.price, tax_amount=line["igp"], line_total=line["total"]))
        item.shelf_qty -= line["qty"]  # sale deducts from the shelf, not the stockroom
    db.session.add(sale)
    db.session.commit()
    return sale
