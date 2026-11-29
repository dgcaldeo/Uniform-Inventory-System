from datetime import date, datetime, time
from flask import Blueprint, render_template
from ..models import Item, Sale, Section, get_setting, size_rank

bp = Blueprint("dashboard", __name__)


@bp.route("/")
def index():
    start = datetime.combine(date.today(), time.min)
    sales = Sale.query.filter(Sale.created_at >= start).all()
    low = Item.query.join(Section).filter(Section.active.is_(True), Item.shelf_qty < int(get_setting("low_stock_threshold"))).all()
    low.sort(key=lambda i: (i.section_id, size_rank(i.size)))
    return render_template("dashboard.html", txn_count=len(sales),
                           revenue=sum(s.total for s in sales), low=low, today=date.today())
