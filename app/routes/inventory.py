from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from .. import db
from ..models import SIZES, Delivery, Item, Section, get_setting, set_setting

bp = Blueprint("inventory", __name__)

PHOTO_TYPES = {"png", "jpg", "jpeg", "webp", "gif"}


def _save_photo(file):
    """Save an uploaded photo into static/uploads. Returns its path inside /static, or None if no file."""
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in PHOTO_TYPES:
        raise ValueError("The photo must be a PNG, JPG, WEBP or GIF image.")
    folder = Path(current_app.static_folder) / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid4().hex}.{ext}"
    file.save(folder / name)
    return f"uploads/{name}"


def _dec(value):
    try:
        d = Decimal(value)
        return d if d >= 0 else None
    except (InvalidOperation, TypeError):
        return None


@bp.route("/stockroom")
def stockroom():
    return render_template("stockroom.html", sections=Section.query.filter_by(active=True).order_by(Section.id).all(),
                           removed=Section.query.filter_by(active=False).order_by(Section.name).all(),
                           deliveries=Delivery.query.order_by(Delivery.id.desc()).limit(8).all(),
                           all_sizes=SIZES)


@bp.route("/stockroom/delivery", methods=["POST"])
def delivery():
    item = db.session.get(Item, request.form.get("item_id", type=int))
    qty = request.form.get("qty", type=int)
    if not item or not qty or qty <= 0:
        flash("Choose an item and enter a quantity above 0.", "error")
    else:
        item.stockroom_qty += qty
        db.session.add(Delivery(item_id=item.id, qty=qty))
        db.session.commit()
        flash(f"Added {qty} pcs of {item.name} to the stockroom.", "success")
    return redirect(url_for("inventory.stockroom"))


@bp.route("/stockroom/merchandise", methods=["POST"])
def add_merchandise():
    """Admin: add a new uniform/merchandise type with its photo, sizes and starting stock."""
    f = request.form
    name, price = f.get("name", "").strip(), _dec(f.get("price"))
    sizes = [s for s in f.getlist("sizes") if s in SIZES]
    sizes += [s.strip() for s in f.get("other_sizes", "").split(",") if s.strip() and s.strip() not in sizes]
    capacity = f.get("capacity", 120, type=int)
    mn, mx, stock = f.get("min_qty", 3, type=int), f.get("max_qty", 25, type=int), f.get("stockroom_qty", 0, type=int)
    problem = None
    if not name:
        problem = "Enter a name for the new merchandise."
    elif Section.query.filter(db.func.lower(Section.name) == name.lower(), Section.active.is_(False)).first():
        problem = f"{name} is in 'Removed merchandise' below. Restore it instead of adding it again."
    elif Section.query.filter(db.func.lower(Section.name) == name.lower()).first():
        problem = f"{name} already exists."
    elif price is None:
        problem = "Enter a valid price."
    elif not sizes:
        problem = "Tick at least one size."
    elif None in (capacity, mn, mx, stock) or capacity < 1 or mn < 0 or mx < max(mn, 1) or stock < 0:
        problem = "Check the shelf capacity, min, max and stock numbers."
    elif mn * len(sizes) > capacity:
        problem = f"The minimums ({mn} x {len(sizes)} sizes) don't fit in a shelf capacity of {capacity}."
    photo = None
    if not problem:
        try:
            photo = _save_photo(request.files.get("photo"))
        except ValueError as err:
            problem = str(err)
    if problem:
        flash(problem, "error")
        return redirect(url_for("inventory.stockroom") + "#admin")
    section = Section(name=name, capacity=capacity, image=photo)
    for size in sizes:
        section.items.append(Item(size=size, price=price, min_qty=mn, max_qty=mx, stockroom_qty=stock))
    db.session.add(section)
    db.session.commit()
    flash(f"Added {name} with {len(sizes)} size(s). Adjust prices per size on the Items & Pricing tab.", "success")
    return redirect(url_for("inventory.stockroom"))


@bp.route("/stockroom/merchandise/<int:section_id>/remove", methods=["POST"])
def remove_merchandise(section_id):
    """Stop selling a product. It is hidden everywhere but past sales and reports are kept; it can be restored."""
    section = db.session.get(Section, section_id)
    if not section or not section.active:
        flash("That merchandise was not found.", "error")
    else:
        section.active = False
        db.session.commit()
        left = section.stockroom_total + section.shelf_total
        note = f" {left} pc(s) were still in stock; they are kept if you restore it." if left else ""
        flash(f"{section.name} removed. Past sales and reports are not affected.{note}", "success")
    return redirect(url_for("inventory.stockroom"))


@bp.route("/stockroom/merchandise/<int:section_id>/restore", methods=["POST"])
def restore_merchandise(section_id):
    section = db.session.get(Section, section_id)
    if not section or section.active:
        flash("That merchandise was not found.", "error")
    else:
        section.active = True
        db.session.commit()
        flash(f"{section.name} is back in the shop.", "success")
    return redirect(url_for("inventory.stockroom"))


@bp.route("/stockroom/merchandise/<int:section_id>/photo", methods=["POST"])
def change_photo(section_id):
    section = db.session.get(Section, section_id)
    try:
        photo = _save_photo(request.files.get("photo"))
    except ValueError as err:
        flash(str(err), "error")
        return redirect(url_for("inventory.stockroom"))
    if not section or not photo:
        flash("Choose a photo to upload.", "error")
    else:
        section.image = photo
        db.session.commit()
        flash(f"Photo updated for {section.name}.", "success")
    return redirect(url_for("inventory.stockroom"))


@bp.route("/items")
def items():
    return render_template("items.html", sections=Section.query.filter_by(active=True).order_by(Section.id).all(),
                           tax_rate=get_setting("tax_rate"), threshold=get_setting("low_stock_threshold"))


@bp.route("/items/add", methods=["POST"])
def add_item():
    f = request.form
    new_name = f.get("new_section", "").strip()
    price, size = _dec(f.get("price")), f.get("size", "").strip()
    if new_name:
        section = Section.query.filter_by(name=new_name).first() or Section(
            name=new_name, capacity=f.get("capacity", 50, type=int))
        if section.id and not section.active:
            flash(f"{new_name} was removed. Restore it on the Delivery / Stockroom tab first.", "error")
            return redirect(url_for("inventory.items"))
        db.session.add(section)
    else:
        section = db.session.get(Section, f.get("section_id", type=int))
    if not section or not size or price is None:
        flash("Pick a section, enter a size and a valid price.", "error")
        return redirect(url_for("inventory.items"))
    if any(i.size.lower() == size.lower() for i in section.items):
        flash(f"{section.name} already has size {size}.", "error")
        return redirect(url_for("inventory.items"))
    db.session.add(Item(section=section, size=size, price=price,
                        min_qty=f.get("min_qty", 5, type=int), max_qty=f.get("max_qty", 25, type=int),
                        stockroom_qty=f.get("stockroom_qty", 0, type=int)))
    db.session.commit()
    flash(f"Added {section.name} — {size}.", "success")
    return redirect(url_for("inventory.items"))


@bp.route("/items/<int:item_id>/edit", methods=["POST"])
def edit_item(item_id):
    item = db.session.get(Item, item_id)
    price = _dec(request.form.get("price"))
    mn, mx = request.form.get("min_qty", type=int), request.form.get("max_qty", type=int)
    if not item or price is None or mn is None or mx is None or mn < 0 or mx < mn:
        flash("Enter a valid price and a max that is at least the min.", "error")
    else:
        item.price, item.min_qty, item.max_qty = price, mn, mx
        db.session.commit()
        flash(f"Updated {item.name}. New prices apply to future sales only.", "success")
    return redirect(url_for("inventory.items"))


@bp.route("/settings", methods=["POST"])
def settings():
    tax, threshold = _dec(request.form.get("tax_rate")), request.form.get("threshold", type=int)
    if tax is None or tax > 100 or threshold is None or threshold < 0:
        flash("Tax must be 0–100 and the threshold 0 or more.", "error")
    else:
        set_setting("tax_rate", tax)
        set_setting("low_stock_threshold", threshold)
        db.session.commit()
        flash("Settings saved.", "success")
    return redirect(url_for("inventory.items"))
