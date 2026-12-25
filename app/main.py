import random

from flask import Blueprint, redirect, render_template, session, url_for

from .auth import login_required
from .models import Restaurant, db
from .picker import weighted_sample
from .restaurants import (
    card_details,
    disliked_ids,
    rating_stats,
    saved_source_ids,
    visible_to,
)

bp = Blueprint("main", __name__)

HOME_PICKS = 6
# An unrated restaurant is weighted like one with an average of 3 stars.
UNRATED_STARS = 3


def recommend(me):
    """Pick restaurants for the home page. Returns (picks, rating stats).

    Up to half come from the user's own restaurants and the rest from other
    people's ones the user may see (public, or friends-only from a friend);
    when one side has too few, the other fills the gap.
    The higher a restaurant's average rating, the more likely it is picked.
    Restaurants the user swiped away (disliked) are never picked.
    """
    disliked = disliked_ids(me)
    mine = db.session.scalars(
        db.select(Restaurant).where(
            Restaurant.user_id == me,
            Restaurant.id.not_in(disliked),
        )
    ).all()
    # Other people's restaurants the user may see: public ones, plus
    # friends-only ones from friends.
    others = db.session.scalars(
        db.select(Restaurant).where(
            visible_to(me),
            # The user's own restaurants are already in `mine`,
            Restaurant.user_id != me,
            # and so are the private copies they saved of public ones.
            Restaurant.id.not_in(saved_source_ids(me)),
            Restaurant.id.not_in(disliked),
        )
    ).all()
    stats = rating_stats([r.id for r in mine + others])

    def weight(restaurant):
        average = stats[restaurant.id][0] if restaurant.id in stats else UNRATED_STARS
        # Squared, so a 5-star restaurant is clearly more likely than a 3-star one.
        return average**2

    mine_count = min(len(mine), max(HOME_PICKS // 2, HOME_PICKS - len(others)))
    picks = weighted_sample(mine, weight, mine_count)
    picks += weighted_sample(others, weight, HOME_PICKS - len(picks))
    random.shuffle(picks)
    # Load what the cards show, but only for the restaurants that were picked.
    db.session.scalars(
        db.select(Restaurant)
        .where(Restaurant.id.in_([r.id for r in picks]))
        .options(*card_details())
    ).all()
    return picks, stats


@bp.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("main.home"))
    return redirect(url_for("auth.login"))


@bp.route("/home")
@login_required
def home():
    me = session["user_id"]
    picks, stats = recommend(me)
    return render_template("home.html", restaurants=picks, stats=stats, me=me)
