import math
import re
from itertools import zip_longest

import sqlalchemy as sa
from sqlalchemy.orm import joinedload, selectinload
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .auth import login_required
from .i18n import t
from .location import get_user_location
from .maps import map_url
from .models import (
    PRICE_LEVELS,
    VISIBILITY_LABELS,
    Dislike,
    Favorite,
    MenuItem,
    Restaurant,
    Review,
    db,
)
from .picker import (
    DISTANCE_OPTIONS,
    MAX_PICK_COUNT,
    choose_many,
    distance_m,
    format_distance,
    within_distance,
)
from .social import are_friends, friend_ids_select, friends_of

bp = Blueprint("restaurants", __name__, url_prefix="/restaurants")

LIMITS = {"name": 50, "address": 200, "category": 30, "note": 200}
LABELS = {"name": "餐廳名稱", "address": "地址", "category": "分類", "note": "備註"}
SCOPES = ("mine", "public", "favorites", "friends")
SCOPE_LABELS = {
    "mine": "我的餐廳",
    "public": "公用餐廳",
    "favorites": "我的收藏",
    "friends": "和好友一起",
}

SORT_LABELS = {"newest": "最新加入", "rating": "評分最高", "distance": "距離最近"}
MAX_CATEGORY_CHIPS = 12
# What a list page can be filtered by; kept when a button on it returns there.
LIST_FILTERS = ("q", "category", "sort")

# Form and query-string values ("1", "500", ...) mapped to their typed keys.
PRICE_CHOICES = {str(level): level for level in PRICE_LEVELS}
DISTANCE_CHOICES = {str(metres): metres for metres in DISTANCE_OPTIONS}
COUNT_CHOICES = {str(n): n for n in range(1, MAX_PICK_COUNT + 1)}

SHARE_MESSAGES = {
    "private": "已設為私人，只有你看得到",
    "friends": "已設為好友可見，你的好友都看得到",
    "public": "已公開到公用資料庫",
}

MAX_ITEMS = 30
MAX_ITEM_NAME = 50
MAX_COMMENT = 200


@bp.record_once
def share_price_levels(state):
    # A global, not a context variable, so imported macros can use it too.
    state.app.jinja_env.globals["PRICE_LEVELS"] = PRICE_LEVELS
    state.app.jinja_env.globals["VISIBILITY_LABELS"] = VISIBILITY_LABELS
    state.app.jinja_env.globals["map_url"] = map_url


# ---------------------------------------------------------------- helpers


def get_scope(value):
    return value if value in SCOPES else "mine"


def blank_form():
    form = {key: "" for key in LIMITS}
    form.update(
        visibility="private",
        price_level="",
        latitude="",
        longitude="",
        items=[],
        stars="",
        review_comment="",
    )
    return form


def parse_stars(raw, comment):
    """Returns (stars or None, error). An empty rating means "no rating"."""
    if not raw:
        if comment:
            return None, t("請選擇評分星數才能留下評價內容")
        return None, None
    if not re.fullmatch(r"[1-5]", raw):
        return None, t("評分必須是 1 到 5 顆星")
    return int(raw), None


def validate(form, parsed):
    """Validate a form dict; fill `parsed` with typed values. Returns an error or None."""
    for key, limit in LIMITS.items():
        if len(form[key]) > limit:
            return t("{field}不能超過 {limit} 個字元", field=t(LABELS[key]), limit=limit)
    if len(form["review_comment"]) > MAX_COMMENT:
        return t("評價內容不能超過 {limit} 個字元", limit=MAX_COMMENT)
    # .get: callers that build the dict themselves may leave visibility out.
    if form.get("visibility", "private") not in VISIBILITY_LABELS:
        return t("可見範圍不正確")

    # Price level: optional, "" means "not sure".
    if form["price_level"] and form["price_level"] not in PRICE_CHOICES:
        return t("價位等級不正確")
    parsed["price_level"] = PRICE_CHOICES.get(form["price_level"])

    # Location: an address, coordinates or both. Never half of the coordinates.
    if form["latitude"] or form["longitude"]:
        try:
            lat, lng = float(form["latitude"]), float(form["longitude"])
        except ValueError:
            return t("座標格式不正確，請重新取得位置")
        if not (
            math.isfinite(lat)
            and math.isfinite(lng)
            and -90 <= lat <= 90
            and -180 <= lng <= 180
        ):
            return t("座標超出範圍，請重新取得位置")
        parsed["latitude"], parsed["longitude"] = lat, lng
    elif not form["address"]:
        return t("請填寫地址或分享目前位置")
    else:
        parsed["latitude"] = parsed["longitude"] = None

    # Menu: blank rows were already dropped by read_form.
    if len(form["items"]) > MAX_ITEMS:
        return t("最多只能新增 {limit} 項餐點", limit=MAX_ITEMS)
    items = []
    for item in form["items"]:
        if not item["name"]:
            return t("請輸入餐點名稱")
        if len(item["name"]) > MAX_ITEM_NAME:
            return t("餐點名稱不能超過 {limit} 個字元", limit=MAX_ITEM_NAME)
        price = None
        if item["price"]:
            if not re.fullmatch(r"[0-9]{1,5}", item["price"]):
                return t("價格必須是 0 到 99999 的整數")
            price = int(item["price"])
        items.append((item["name"], price))
    parsed["items"] = items

    stars, error = parse_stars(form["stars"], form["review_comment"])
    if error:
        return error
    parsed["stars"] = stars
    return None


def read_form():
    """Read the restaurant form. Returns (form for re-display, parsed values, error)."""
    form = {key: request.form.get(key, "").strip() for key in LIMITS}
    form["visibility"] = request.form.get("visibility", "").strip()
    if not form["visibility"]:
        # Older forms (and tests) send only the is_public checkbox.
        form["visibility"] = "public" if request.form.get("is_public") else "private"
    form["price_level"] = request.form.get("price_level", "").strip()
    form["latitude"] = request.form.get("latitude", "").strip()
    form["longitude"] = request.form.get("longitude", "").strip()
    form["stars"] = request.form.get("stars", "").strip()
    form["review_comment"] = request.form.get("review_comment", "").strip()

    names = request.form.getlist("item_name")
    prices = request.form.getlist("item_price")
    rows = [
        {"name": name.strip(), "price": price.strip()}
        for name, price in zip_longest(names, prices, fillvalue="")
    ]
    form["items"] = [row for row in rows if row["name"] or row["price"]]

    parsed = {}
    return form, parsed, validate(form, parsed)


def form_from_restaurant(restaurant, me):
    form = {key: getattr(restaurant, key) for key in LIMITS}
    form["visibility"] = restaurant.visibility
    form["price_level"] = (
        "" if restaurant.price_level is None else str(restaurant.price_level)
    )
    form["latitude"] = "" if restaurant.latitude is None else str(restaurant.latitude)
    form["longitude"] = "" if restaurant.longitude is None else str(restaurant.longitude)
    form["items"] = [
        {"name": item.name, "price": "" if item.price is None else str(item.price)}
        for item in restaurant.menu_items
    ]
    mine = my_review(restaurant, me)
    form["stars"] = str(mine.stars) if mine else ""
    form["review_comment"] = mine.comment if mine else ""
    return form


def apply_form(restaurant, form, parsed):
    for key in LIMITS:
        setattr(restaurant, key, form[key])
    restaurant.visibility = form["visibility"]
    restaurant.price_level = parsed["price_level"]
    restaurant.latitude = parsed["latitude"]
    restaurant.longitude = parsed["longitude"]
    # Replacing the list also deletes the old rows (delete-orphan).
    restaurant.menu_items = [
        MenuItem(name=name, price=price) for name, price in parsed["items"]
    ]


def my_review(restaurant, me):
    return next((r for r in restaurant.reviews if r.user_id == me), None)


def set_my_review(restaurant, me, stars, comment):
    """Create, update or (when stars is None) remove the user's own review."""
    existing = my_review(restaurant, me)
    if stars is None:
        if existing:
            restaurant.reviews.remove(existing)
    elif existing:
        existing.stars = stars
        existing.comment = comment
    else:
        restaurant.reviews.append(Review(user_id=me, stars=stars, comment=comment))


def get_owned(restaurant_id):
    """Load a restaurant that must belong to the current user."""
    restaurant = db.get_or_404(Restaurant, restaurant_id)
    if restaurant.user_id != session["user_id"]:
        abort(403)
    return restaurant


def can_see(restaurant, me):
    """Python twin of visible_to(): own, public, or friends-only from a friend."""
    if restaurant.user_id == me or restaurant.is_public:
        return True
    return bool(restaurant.friends_only) and are_friends(me, restaurant.user_id)


def get_visible(restaurant_id):
    """Load a restaurant the current user may see (see can_see)."""
    restaurant = db.get_or_404(Restaurant, restaurant_id)
    if not can_see(restaurant, session["user_id"]):
        abort(404)
    return restaurant


def shared_with_friends():
    """Restaurants an owner lets friends see: public or friends-only."""
    return sa.or_(Restaurant.is_public.is_(True), Restaurant.friends_only.is_(True))


def visible_to(me):
    """WHERE clause for every restaurant `me` may see (SQL twin of can_see)."""
    return sa.or_(
        Restaurant.user_id == me,
        Restaurant.is_public.is_(True),
        sa.and_(
            Restaurant.friends_only.is_(True),
            Restaurant.user_id.in_(friend_ids_select(me)),
        ),
    )


def chosen_friends(me, raw_ids, friends=None):
    """The friends among raw_ids (from the query string), in friends_of order.

    Ids that are not a current friend of `me` are ignored, so a forged id
    cannot reveal anyone else's friends-only restaurants. Pass `friends`
    (the result of friends_of(me)) when the caller already has it, so the
    list is not loaded twice.
    """
    if friends is None:
        friends = friends_of(me)
    wanted = set(raw_ids)
    return [user for user in friends if user.id in wanted]


def card_details():
    """Loader options for everything a card shows, so a page of cards needs a
    few queries in total instead of several per card."""
    return (
        joinedload(Restaurant.owner),
        selectinload(Restaurant.menu_items),
        selectinload(Restaurant.reviews).joinedload(Review.user),
    )


def categories_in(scope_stmt):
    """The categories used in a scope_query() statement, most common first."""
    ids = scope_stmt.with_only_columns(Restaurant.id)
    return db.session.scalars(
        db.select(Restaurant.category)
        .where(Restaurant.id.in_(ids), Restaurant.category != "")
        .group_by(Restaurant.category)
        .order_by(sa.func.count().desc(), Restaurant.category)
    ).all()


def known_categories(me):
    """Suggestions for the category field of the restaurant form."""
    return categories_in(db.select(Restaurant).where(visible_to(me)))


def distances_from(origin, restaurants):
    """{restaurant_id: metres} for the restaurants that have coordinates."""
    return {
        r.id: distance_m(*origin, r.latitude, r.longitude)
        for r in restaurants
        if r.latitude is not None and r.longitude is not None
    }


def sort_restaurants(items, sort, stats, distances):
    """Sort a newest-first list. Unrated or unlocated restaurants go last, and
    equal ones stay newest first because sorted() is stable."""
    if sort == "rating":
        return sorted(items, key=lambda r: stats.get(r.id, (0, 0)), reverse=True)
    if sort == "distance":
        return sorted(items, key=lambda r: distances.get(r.id, math.inf))
    return items


def rating_stats(restaurant_ids):
    """{restaurant_id: (average stars, number of ratings)} for rated restaurants."""
    if not restaurant_ids:
        return {}
    rows = db.session.execute(
        db.select(Review.restaurant_id, sa.func.avg(Review.stars), sa.func.count(Review.id))
        .where(Review.restaurant_id.in_(restaurant_ids))
        .group_by(Review.restaurant_id)
    ).all()
    return {rid: (float(avg), count) for rid, avg, count in rows}


def favorite_ids(me):
    return set(
        db.session.scalars(
            db.select(Favorite.restaurant_id).where(Favorite.user_id == me)
        )
    )


def disliked_ids(me):
    """Restaurants the user swiped away on the home page."""
    return set(
        db.session.scalars(
            db.select(Dislike.restaurant_id).where(Dislike.user_id == me)
        )
    )


def saved_source_ids(me):
    """Public restaurants the user already saved a private copy of."""
    return set(
        db.session.scalars(
            db.select(Restaurant.source_id).where(
                Restaurant.user_id == me, Restaurant.source_id.is_not(None)
            )
        )
    )


def save_private_copy(source, me):
    """Add a private copy of a public restaurant to the user's own list.

    Returns the new row, or None if the user already saved a copy.
    The caller commits.
    """
    already_saved = db.session.scalar(
        db.select(Restaurant.id).filter_by(user_id=me, source_id=source.id)
    )
    if already_saved:
        return None
    copy = Restaurant(
        user_id=me,
        name=source.name,
        address=source.address,
        category=source.category,
        note=source.note,
        is_public=False,
        price_level=source.price_level,
        latitude=source.latitude,
        longitude=source.longitude,
        source_id=source.id,
        # Reviews and favorites are personal and are not copied.
        menu_items=[
            MenuItem(name=item.name, price=item.price) for item in source.menu_items
        ],
    )
    db.session.add(copy)
    return copy


def scope_query(scope, me, friend_ids=()):
    """The select statement for one of the list tabs.

    friend_ids is only used by the "friends" scope and must already be checked
    with chosen_friends().
    """
    if scope == "public":
        return db.select(Restaurant).where(Restaurant.is_public.is_(True))
    if scope == "favorites":
        return (
            db.select(Restaurant)
            .join(Favorite, Favorite.restaurant_id == Restaurant.id)
            .where(
                Favorite.user_id == me,
                # A favorite that is no longer visible simply disappears.
                visible_to(me),
            )
        )
    if scope == "friends":
        return db.select(Restaurant).where(
            sa.or_(
                Restaurant.user_id == me,
                sa.and_(
                    Restaurant.user_id.in_(list(friend_ids)),
                    shared_with_friends(),
                ),
            )
        )
    return db.select(Restaurant).where(Restaurant.user_id == me)


def parse_pick_filters(distance, prices):
    """Returns (max metres or None, set of price levels, error or None)."""
    if distance and distance not in DISTANCE_CHOICES:
        return None, set(), t("距離選項不正確")
    if any(price not in PRICE_CHOICES for price in prices):
        return None, set(), t("價位選項不正確")
    return DISTANCE_CHOICES.get(distance), {PRICE_CHOICES[p] for p in prices}, None


def draw(scope, me, max_m, levels, origin, last_ids, pick_count, friend_ids=()):
    """Pick up to pick_count random restaurants, in random order.

    Returns (list of result dicts, candidate count). The list is empty when
    nothing matches, and shorter than pick_count when fewer restaurants match.
    Restaurants in last_ids (the previous draw) are avoided when possible.
    friend_ids is passed on to scope_query for the "friends" scope.

    Missing data never rules a restaurant out: one without coordinates or
    without a price level stays a candidate, and the result says so.
    """
    stmt = scope_query(scope, me, friend_ids)
    if levels:
        stmt = stmt.where(
            sa.or_(
                Restaurant.price_level.in_(levels),
                Restaurant.price_level.is_(None),
            )
        )
    rows = db.session.scalars(stmt).all()

    if max_m is None:
        candidates = [(restaurant, None) for restaurant in rows]
    else:
        candidates = within_distance(rows, origin, max_m)

    results = [
        {
            "restaurant": restaurant,
            "distance": None if metres is None else format_distance(metres),
            "unknown_distance": max_m is not None and metres is None,
            "unknown_price": bool(levels) and restaurant.price_level is None,
        }
        for restaurant, metres in choose_many(candidates, pick_count, last_ids)
    ]
    return results, len(candidates)


def back_to_list(restaurant_id=None):
    """Go back to where the action was triggered (detail page or a list tab)."""
    if restaurant_id is not None and request.form.get("return_to") == "detail":
        return redirect(url_for("restaurants.detail", restaurant_id=restaurant_id))
    scope = get_scope(request.form.get("scope"))
    # Keep the friends picked on the "friends" tab; index() re-checks them.
    friends = request.form.getlist("friend", type=int) if scope == "friends" else []
    filters = {key: request.form.get(key) or None for key in LIST_FILTERS}
    return redirect(
        url_for("restaurants.index", scope=scope, friend=friends or None, **filters)
    )


# ------------------------------------------------------------------ pages


@bp.route("/")
def index():
    """The restaurant list. Without logging in, only the public tab opens."""
    scope = get_scope(request.args.get("scope"))
    if g.user is None and scope != "public":
        return redirect(url_for("auth.login"))
    me = g.user.id if g.user else None
    q = request.args.get("q", "").strip()
    # Friends are only needed on the "friends" tab, so other tabs skip the query.
    friends, chosen_ids = [], []
    if scope == "friends":
        friends = friends_of(me)
        raw_ids = request.args.getlist("friend", type=int)
        chosen_ids = [user.id for user in chosen_friends(me, raw_ids, friends)]
    stmt = scope_query(scope, me, chosen_ids)

    category = request.args.get("category", "").strip()
    categories = categories_in(stmt)[:MAX_CATEGORY_CHIPS]
    if category:
        stmt = stmt.where(Restaurant.category == category)
        if category not in categories:
            categories.append(category)  # so the active filter is always shown

    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(
            sa.or_(
                Restaurant.name.ilike(pattern),
                Restaurant.category.ilike(pattern),
                Restaurant.address.ilike(pattern),
                Restaurant.menu_items.any(MenuItem.name.ilike(pattern)),
            )
        )

    items = db.session.scalars(
        stmt.order_by(Restaurant.id.desc()).options(*card_details())
    ).all()
    stats = rating_stats([r.id for r in items])

    sort = request.args.get("sort", "")
    if sort not in SORT_LABELS:
        sort = "newest"
    distances, sort_error = {}, None
    if sort == "distance":
        location = get_user_location()
        if location is None:
            sort_error = t("無法取得你的位置，先依最新加入排序。請允許瀏覽器定位後再試一次")
        else:
            origin = (location.latitude, location.longitude)
            distances = distances_from(origin, items)
    items = sort_restaurants(items, sort, stats, distances)

    return render_template(
        "restaurants.html",
        restaurants=items,
        scope=scope,
        q=q,
        category=category,
        categories=categories,
        sort=sort,
        sort_labels=SORT_LABELS,
        sort_error=sort_error,
        distances={rid: format_distance(m) for rid, m in distances.items()},
        me=me,
        stats=stats,
        fav_ids=favorite_ids(me),
        saved_ids=saved_source_ids(me),
        friends=friends,
        chosen_ids=chosen_ids,
    )


@bp.route("/pick")
@login_required
def pick():
    """Random pick page. Drawing changes nothing, so it is a plain GET form."""
    me = session["user_id"]
    scope = get_scope(request.args.get("scope"))
    distance = request.args.get("distance", "")
    prices = request.args.getlist("price")
    drawn = request.args.get("draw") == "1"
    count_raw = request.args.get("count", "")
    pick_count = COUNT_CHOICES.get(count_raw, 1)
    # Always loaded: the checkboxes are on the page for every scope, so the
    # browser can show them as soon as "和好友一起" is selected.
    friends = friends_of(me)
    raw_ids = request.args.getlist("friend", type=int)
    chosen_ids = [user.id for user in chosen_friends(me, raw_ids, friends)]
    results, count, error = [], 0, None

    if drawn:
        max_m, levels, error = parse_pick_filters(distance, prices)
        if error is None and count_raw and count_raw not in COUNT_CHOICES:
            error = t("抽取數量不正確")
        origin = None
        if error is None and max_m is not None:
            location = get_user_location()
            if location is None:
                error = t("無法取得你的位置：請允許瀏覽器定位，或把距離改成「不限」")
            else:
                origin = (location.latitude, location.longitude)
        if error is None:
            last_ids = request.args.getlist("last", type=int)
            results, count = draw(
                scope, me, max_m, levels, origin, last_ids, pick_count, chosen_ids
            )

    return render_template(
        "restaurant_pick.html",
        scope=scope,
        distance=distance,
        prices=prices,
        drawn=drawn,
        error=error,
        results=results,
        count=count,
        pick_count=pick_count,
        count_options=range(1, MAX_PICK_COUNT + 1),
        stats=rating_stats([item["restaurant"].id for item in results]),
        scope_labels=SCOPE_LABELS,
        distance_options=DISTANCE_OPTIONS,
        me=me,
        friends=friends,
        chosen_ids=chosen_ids,
    )


@bp.route("/<int:restaurant_id>")
def detail(restaurant_id):
    """One restaurant. Without logging in, only public ones open."""
    if g.user is None:
        me = None
        restaurant = db.session.get(Restaurant, restaurant_id)
        if restaurant is None or not restaurant.is_public:
            # The same answer for both, so guests cannot probe for private ones.
            return redirect(url_for("auth.login"))
    else:
        me = g.user.id
        restaurant = get_visible(restaurant_id)
    return render_template(
        "restaurant_detail.html",
        r=restaurant,
        me=me,
        stats=rating_stats([restaurant.id]),
        mine=my_review(restaurant, me),
        fav_ids=favorite_ids(me),
        saved_ids=saved_source_ids(me),
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    me = session["user_id"]
    form = blank_form()
    if request.method == "POST":
        form, parsed, error = read_form()
        if error is None:
            restaurant = Restaurant(user_id=me)
            apply_form(restaurant, form, parsed)
            set_my_review(restaurant, me, parsed["stars"], form["review_comment"])
            db.session.add(restaurant)
            db.session.commit()
            flash(t("已新增餐廳"), "success")
            return redirect(url_for("restaurants.index"))
        flash(error, "error")

    return render_template(
        "restaurant_form.html",
        form=form,
        heading=t("新增餐廳"),
        submit_label=t("新增"),
        categories=known_categories(me),
    )


@bp.route("/<int:restaurant_id>/edit", methods=["GET", "POST"])
@login_required
def edit(restaurant_id):
    me = session["user_id"]
    restaurant = get_owned(restaurant_id)
    form = form_from_restaurant(restaurant, me)

    if request.method == "POST":
        form, parsed, error = read_form()
        if error is None:
            apply_form(restaurant, form, parsed)
            set_my_review(restaurant, me, parsed["stars"], form["review_comment"])
            db.session.commit()
            flash(t("已更新餐廳"), "success")
            return redirect(url_for("restaurants.index"))
        flash(error, "error")

    return render_template(
        "restaurant_form.html",
        form=form,
        heading=t("編輯餐廳"),
        submit_label=t("儲存"),
        categories=known_categories(me),
    )


# ---------------------------------------------------------------- actions


@bp.post("/<int:restaurant_id>/share")
@login_required
def toggle_share(restaurant_id):
    """Set who can see a restaurant.

    The buttons send visibility=private/friends/public. Without it the old
    behaviour stays: a public restaurant becomes private, anything else public.
    """
    restaurant = get_owned(restaurant_id)
    value = request.form.get("visibility", "")
    if not value:
        value = "private" if restaurant.is_public else "public"
    if value not in VISIBILITY_LABELS:
        abort(400)
    restaurant.visibility = value
    db.session.commit()
    flash(t(SHARE_MESSAGES[value]), "success")
    return back_to_list(restaurant.id)


@bp.post("/<int:restaurant_id>/save")
@login_required
def save_copy(restaurant_id):
    me = session["user_id"]
    source = db.get_or_404(Restaurant, restaurant_id)
    # Only other people's public restaurants can be saved.
    if not source.is_public or source.user_id == me:
        abort(404)

    if save_private_copy(source, me) is None:
        flash(t("這間餐廳已在你的清單中"), "error")
    else:
        db.session.commit()
        flash(t("已存入我的清單"), "success")
    return back_to_list(source.id)


@bp.post("/<int:restaurant_id>/swipe")
@login_required
def swipe(restaurant_id):
    """Home page swipe, sent by static/swipe.js. Answers with JSON.

    like:    save a copy of someone else's public restaurant to my list. A
             friends-only restaurant may not be copied (see save_copy), so it
             becomes a favorite instead. My own restaurants stay as they are.
    dislike: remember it, so the home page does not recommend it again.
    """
    me = session["user_id"]
    restaurant = get_visible(restaurant_id)
    data = request.get_json(silent=True)
    direction = data.get("direction") if isinstance(data, dict) else None
    if direction not in ("like", "dislike"):
        return {"ok": False, "error": "invalid direction"}, 400

    saved = False
    friends_only = restaurant.user_id != me and not restaurant.is_public
    if direction == "like":
        if friends_only:
            already = db.session.scalar(
                db.select(Favorite.id).filter_by(user_id=me, restaurant_id=restaurant.id)
            )
            if not already:
                db.session.add(Favorite(user_id=me, restaurant_id=restaurant.id))
        elif restaurant.user_id != me:
            saved = save_private_copy(restaurant, me) is not None
    elif restaurant.id not in disliked_ids(me):
        db.session.add(Dislike(user_id=me, restaurant_id=restaurant.id))
    try:
        db.session.commit()
    except sa.exc.IntegrityError:
        # Two swipes arrived at once; the dislike is already recorded.
        db.session.rollback()
    return {"ok": True, "saved": saved, "friends_only": friends_only}


@bp.post("/<int:restaurant_id>/delete")
@login_required
def delete(restaurant_id):
    restaurant = get_owned(restaurant_id)
    # Copies saved by others keep working; they just lose the link to the source.
    db.session.execute(
        sa.update(Restaurant)
        .where(Restaurant.source_id == restaurant.id)
        .values(source_id=None)
    )
    # Menu items, reviews and favorites are removed by the ORM cascade.
    db.session.delete(restaurant)
    db.session.commit()
    flash(t("已刪除餐廳"), "success")
    return back_to_list()


@bp.post("/<int:restaurant_id>/favorite")
@login_required
def favorite(restaurant_id):
    me = session["user_id"]
    restaurant = get_visible(restaurant_id)
    exists = db.session.scalar(
        db.select(Favorite.id).filter_by(user_id=me, restaurant_id=restaurant.id)
    )
    if not exists:
        db.session.add(Favorite(user_id=me, restaurant_id=restaurant.id))
        db.session.commit()
    flash(t("已加入收藏"), "success")
    return back_to_list(restaurant.id)


@bp.post("/<int:restaurant_id>/unfavorite")
@login_required
def unfavorite(restaurant_id):
    me = session["user_id"]
    db.session.execute(
        sa.delete(Favorite).where(
            Favorite.user_id == me, Favorite.restaurant_id == restaurant_id
        )
    )
    db.session.commit()
    flash(t("已取消收藏"), "success")
    return back_to_list(restaurant_id)


@bp.post("/<int:restaurant_id>/review")
@login_required
def review(restaurant_id):
    me = session["user_id"]
    restaurant = get_visible(restaurant_id)
    comment = request.form.get("review_comment", "").strip()
    stars, error = parse_stars(request.form.get("stars", "").strip(), comment)
    if error is None and stars is None:
        error = t("請選擇評分星數")
    if error is None and len(comment) > MAX_COMMENT:
        error = t("評價內容不能超過 {limit} 個字元", limit=MAX_COMMENT)

    if error:
        flash(error, "error")
    else:
        set_my_review(restaurant, me, stars, comment)
        db.session.commit()
        flash(t("已送出評價"), "success")
    return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))


@bp.post("/<int:restaurant_id>/review/delete")
@login_required
def delete_review(restaurant_id):
    me = session["user_id"]
    restaurant = get_visible(restaurant_id)
    set_my_review(restaurant, me, None, "")
    db.session.commit()
    flash(t("已刪除我的評價"), "success")
    return redirect(url_for("restaurants.detail", restaurant_id=restaurant.id))
