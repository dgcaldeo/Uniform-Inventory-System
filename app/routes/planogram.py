from datetime import datetime, timedelta
from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import func
from .. import db
from ..algorithms.allocation import dp_allocate, equal_split_allocate, greedy_allocate, total_value
from ..models import Item, Sale, SaleItem, Section, cabinet_capacity, get_setting, set_setting, size_rank

bp = Blueprint("planogram", __name__, url_prefix="/planogram")


def _cabinet_items():
    """Every item of every active product: product order, then XS -> 6XL."""
    items = Item.query.join(Section).filter(Section.active.is_(True)).all()
    return sorted(items, key=lambda i: (i.section_id, size_rank(i.size), i.id))


def _place(items, cols):
    """Give each item a cabinet cell. Unplaced items take the first free cells; a new product starts on a new row."""
    used, changed = set(), False
    for it in items:
        if it.cab_pos is not None and it.cab_pos >= 0 and it.cab_pos not in used:
            used.add(it.cab_pos)
        else:
            it.cab_pos = None
    nxt, last_section = 0, None
    for it in items:
        if it.cab_pos is None:
            if it.section_id != last_section and nxt % cols:
                nxt += cols - nxt % cols
            last_section = it.section_id
            while nxt in used:
                nxt += 1
            it.cab_pos = nxt
            used.add(nxt)
            nxt += 1
            changed = True
    if changed:
        db.session.commit()


def _allocation_items(items):
    """Value = units sold in the last 30 days + 1. Limits come from shelf + stockroom stock."""
    since = datetime.now() - timedelta(days=30)
    sold = dict(db.session.query(SaleItem.item_id, func.sum(SaleItem.qty)).join(Sale)
                .filter(Sale.created_at >= since).group_by(SaleItem.item_id).all())
    out = []
    for it in items:
        mx = min(it.max_qty, it.shelf_qty + it.stockroom_qty)
        out.append({"id": it.id, "weight": 1, "value": int(sold.get(it.id, 0)) + 1,
                    "min": min(it.min_qty, mx), "max": mx})
    return out


@bp.route("/")
def index():
    cols = max(2, int(get_setting("cabinet_cols")))
    items = _cabinet_items()
    _place(items, cols)
    by_pos = {i.cab_pos: i for i in items}
    top = max(by_pos) if by_pos else 0
    rows = max(top // cols + 1, -(-len(items) // cols)) + 1  # one spare row so items can be moved into empty cells
    plan = session.get("plan")
    target = plan["target"] if plan else {}
    moves = []
    for it in items:
        move = target.get(str(it.id), it.shelf_qty) - it.shelf_qty
        if plan and move > 0:
            moves.append((it, target[str(it.id)], move))
    return render_template("planogram.html", cells=[(p, by_pos.get(p)) for p in range(rows * cols)],
                           sections=Section.query.filter_by(active=True).order_by(Section.id).all(),
                           cols=cols, cap=cabinet_capacity(), shelf_total=sum(i.shelf_qty for i in items),
                           plan=plan, target=target, moves=moves)


@bp.route("/generate", methods=["POST"])
def generate():
    items = _cabinet_items()
    alloc_items, cap = _allocation_items(items), cabinet_capacity()
    try:
        dp = dp_allocate(alloc_items, cap)
    except ValueError as err:
        flash(str(err), "error")
        return redirect(url_for("planogram.index"))
    session["plan"] = {"target": {str(k): v for k, v in dp.items()},
                       "totals": {"dp": total_value(alloc_items, dp),
                                  "greedy": total_value(alloc_items, greedy_allocate(alloc_items, cap)),
                                  "equal": total_value(alloc_items, equal_split_allocate(alloc_items, cap))}}
    return redirect(url_for("planogram.index"))


@bp.route("/confirm", methods=["POST"])
def confirm():
    plan = session.pop("plan", None)
    if not plan:
        flash("Generate a planogram first.", "error")
        return redirect(url_for("planogram.index"))
    items = _cabinet_items()
    free = cabinet_capacity() - sum(i.shelf_qty for i in items)
    refilled = pcs = 0
    for it in items:
        move = max(0, plan["target"].get(str(it.id), it.shelf_qty) - it.shelf_qty)
        move = min(move, it.stockroom_qty, max(free, 0))  # never exceed stockroom stock or cabinet capacity
        if move:
            it.shelf_qty += move
            it.stockroom_qty -= move
            free -= move
            refilled += 1
            pcs += move
    db.session.commit()
    flash(f"Restock confirmed: {pcs} pcs moved from the stockroom to the cabinet ({refilled} items refilled).", "success")
    return redirect(url_for("planogram.index"))


@bp.route("/capacity", methods=["POST"])
def capacity():
    cap, cols = request.form.get("capacity", type=int), request.form.get("cols", type=int)
    if not cap or cap < 1 or not cols or not 2 <= cols <= 20:
        flash("Enter a capacity of at least 1 piece and 2 to 20 cubbies per row.", "error")
    else:
        set_setting("cabinet_capacity", cap)
        set_setting("cabinet_cols", cols)
        session.pop("plan", None)  # the old plan was built for the old capacity
        db.session.commit()
        held = sum(i.shelf_qty for i in _cabinet_items())
        if held > cap:
            flash(f"Saved, but the cabinet holds {held} pcs, above {cap}.", "warning")
        else:
            flash(f"Cabinet capacity set to {cap} pcs, {cols} cubbies per row.", "success")
    return redirect(url_for("planogram.index"))


@bp.route("/move", methods=["POST"])
def move():
    """Drag and drop: put an item in a cell; if the cell is taken, the two items swap places."""
    data = request.get_json(silent=True) or {}
    item_id, pos = data.get("item_id"), data.get("pos")
    item = db.session.get(Item, item_id) if isinstance(item_id, int) else None
    if not item or not isinstance(pos, int) or not 0 <= pos < 1000:
        return jsonify(ok=False), 400
    other = (Item.query.join(Section).filter(Section.active.is_(True), Item.cab_pos == pos, Item.id != item.id).first())
    if other:
        other.cab_pos = item.cab_pos
    item.cab_pos = pos
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/reset-layout", methods=["POST"])
def reset_layout():
    for it in _cabinet_items():
        it.cab_pos = None
    db.session.commit()
    flash("Cabinet layout reset: one product per row, sizes XS to 6XL.", "success")
    return redirect(url_for("planogram.index"))
