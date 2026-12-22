"""Friends. A sends B a friend request; once B accepts, the two are friends.

Friendship is symmetric and only an accepted request counts: a pending
request gives the sender no access to anything.
"""

import sqlalchemy as sa
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from .auth import login_required
from .i18n import is_local_path, t
from .models import FriendRequest, Friendship, User, db

bp = Blueprint("social", __name__)

MAX_SEARCH_RESULTS = 20

# How the viewer relates to another user; decides which buttons to show.
FRIEND = "friend"
SENT = "sent"  # the viewer sent a request that is still pending
RECEIVED = "received"  # the other user sent the viewer a pending request
NONE = "none"


# ---------------------------------------------------------------- queries


def friendship_row(user_id, other_id):
    low, high = Friendship.pair(user_id, other_id)
    return db.session.scalar(
        db.select(Friendship).filter_by(user_low_id=low, user_high_id=high)
    )


def are_friends(user_id, other_id):
    if user_id is None or other_id is None or user_id == other_id:
        return False
    return friendship_row(user_id, other_id) is not None


def friend_ids_select(user_id):
    """A SELECT of the ids of user_id's friends, for use inside other queries."""
    # Each pair is stored once, so the friend is whichever side is not user_id.
    return db.select(
        sa.case(
            (Friendship.user_low_id == user_id, Friendship.user_high_id),
            else_=Friendship.user_low_id,
        )
    ).where(
        sa.or_(Friendship.user_low_id == user_id, Friendship.user_high_id == user_id)
    )


def friend_id_set(user_id):
    """The ids of user_id's friends, for checking many users at once."""
    return set(db.session.scalars(friend_ids_select(user_id)))


def friends_of(user_id):
    return db.session.scalars(
        db.select(User).where(User.id.in_(friend_ids_select(user_id))).order_by(User.id)
    ).all()


def friend_count(user_id):
    return db.session.scalar(
        db.select(sa.func.count()).where(
            sa.or_(
                Friendship.user_low_id == user_id, Friendship.user_high_id == user_id
            )
        )
    )


def pending_request(sender_id, receiver_id):
    return db.session.scalar(
        db.select(FriendRequest).filter_by(sender_id=sender_id, receiver_id=receiver_id)
    )


def received_request_count(user_id):
    """Pending requests waiting for user_id; shown on every page's button bar."""
    return db.session.scalar(
        db.select(sa.func.count()).where(FriendRequest.receiver_id == user_id)
    )


def requests_received_by(user_id):
    """Users who sent user_id a pending request, newest first."""
    return db.session.scalars(
        db.select(User)
        .join(FriendRequest, FriendRequest.sender_id == User.id)
        .where(FriendRequest.receiver_id == user_id)
        .order_by(FriendRequest.id.desc())
    ).all()


def requests_sent_by(user_id):
    """Users user_id sent a pending request to, newest first."""
    return db.session.scalars(
        db.select(User)
        .join(FriendRequest, FriendRequest.receiver_id == User.id)
        .where(FriendRequest.sender_id == user_id)
        .order_by(FriendRequest.id.desc())
    ).all()


def sent_ids(user_id):
    return set(
        db.session.scalars(
            db.select(FriendRequest.receiver_id).where(FriendRequest.sender_id == user_id)
        )
    )


def received_ids(user_id):
    return set(
        db.session.scalars(
            db.select(FriendRequest.sender_id).where(FriendRequest.receiver_id == user_id)
        )
    )


def relation(user_id, other_id):
    """FRIEND, SENT, RECEIVED or NONE, as seen by user_id."""
    if are_friends(user_id, other_id):
        return FRIEND
    # Checked before SENT: if both sides somehow have a request, accepting fixes it.
    if pending_request(other_id, user_id) is not None:
        return RECEIVED
    if pending_request(user_id, other_id) is not None:
        return SENT
    return NONE


class Relations:
    """relation() for many users with three queries in total, for user lists."""

    def __init__(self, user_id):
        self.friends = friend_id_set(user_id)
        self.received = received_ids(user_id)
        self.sent = sent_ids(user_id)

    def __call__(self, other_id):
        if other_id in self.friends:
            return FRIEND
        if other_id in self.received:
            return RECEIVED
        if other_id in self.sent:
            return SENT
        return NONE


def search_users(q, exclude_id):
    # Treat % and _ in the query as plain characters, not wildcards.
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    return db.session.scalars(
        db.select(User)
        .where(
            User.id != exclude_id,
            sa.or_(
                User.username.ilike(pattern, escape="\\"),
                User.nickname.ilike(pattern, escape="\\"),
            ),
        )
        .order_by(User.id)
        .limit(MAX_SEARCH_RESULTS)
    ).all()


# ---------------------------------------------------------------- changes


def delete_requests_between(user_id, other_id):
    db.session.execute(
        sa.delete(FriendRequest).where(
            sa.or_(
                sa.and_(
                    FriendRequest.sender_id == user_id,
                    FriendRequest.receiver_id == other_id,
                ),
                sa.and_(
                    FriendRequest.sender_id == other_id,
                    FriendRequest.receiver_id == user_id,
                ),
            )
        )
    )


def make_friends(user_id, other_id):
    """Make the two users friends and clear their requests. Commits.

    Safe to call when they already are friends (a double click, say).
    """
    delete_requests_between(user_id, other_id)
    if friendship_row(user_id, other_id) is None:
        db.session.add(Friendship.of(user_id, other_id))
    try:
        db.session.commit()
    except IntegrityError:
        # Another request made them friends first; that row is all we need.
        db.session.rollback()
        delete_requests_between(user_id, other_id)
        db.session.commit()


def back_to(user_id):
    """Return to the page the button was on, or to the user's profile."""
    target = request.form.get("next", "")
    if is_local_path(target):
        return redirect(target)
    return redirect(url_for("users.profile", user_id=user_id))


def other_user(user_id):
    """The user a button acts on: 404 if missing, or if it is the viewer."""
    user = db.get_or_404(User, user_id)
    if user.id == g.user.id:
        abort(404)
    return user


@bp.app_context_processor
def social_helpers():
    # Lets the templates ask about friends without each view passing it.
    return {
        "friend_relation": relation,
        "friend_count": friend_count,
        "received_request_count": received_request_count,
    }


# ---------------------------------------------------------------- views


@bp.post("/users/<int:user_id>/friend-request")
@login_required
def send_request(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == g.user.id:
        flash(t("不能加自己為好友"), "error")
        return back_to(user.id)

    current = relation(g.user.id, user.id)
    if current == FRIEND:
        flash(t("你和 {name} 已經是好友", name=user.display_name), "success")
    elif current == RECEIVED:
        # They already asked us, so this counts as accepting.
        make_friends(g.user.id, user.id)
        flash(t("你和 {name} 已成為好友", name=user.display_name), "success")
    elif current == SENT:
        flash(t("已經送出好友邀請給 {name}，等待對方同意", name=user.display_name), "success")
    else:
        db.session.add(FriendRequest(sender_id=g.user.id, receiver_id=user.id))
        try:
            db.session.commit()
        except IntegrityError:
            # A double click raced us; the request already exists.
            db.session.rollback()
        flash(t("已送出好友邀請給 {name}", name=user.display_name), "success")
    return back_to(user.id)


@bp.post("/users/<int:user_id>/friend-request/accept")
@login_required
def accept_request(user_id):
    user = other_user(user_id)
    # Only a request sent *to* the viewer can be accepted.
    if pending_request(user.id, g.user.id) is not None:
        make_friends(g.user.id, user.id)
        flash(t("你和 {name} 已成為好友", name=user.display_name), "success")
    elif are_friends(g.user.id, user.id):
        flash(t("你和 {name} 已經是好友", name=user.display_name), "success")
    else:
        flash(t("找不到這個好友邀請，對方可能已經取消了"), "error")
    return back_to(user.id)


@bp.post("/users/<int:user_id>/friend-request/decline")
@login_required
def decline_request(user_id):
    user = other_user(user_id)
    result = db.session.execute(
        sa.delete(FriendRequest).where(
            FriendRequest.sender_id == user.id, FriendRequest.receiver_id == g.user.id
        )
    )
    db.session.commit()
    if result.rowcount:
        flash(t("已拒絕 {name} 的好友邀請", name=user.display_name), "success")
    else:
        flash(t("找不到這個好友邀請"), "error")
    return back_to(user.id)


@bp.post("/users/<int:user_id>/friend-request/cancel")
@login_required
def cancel_request(user_id):
    user = other_user(user_id)
    result = db.session.execute(
        sa.delete(FriendRequest).where(
            FriendRequest.sender_id == g.user.id, FriendRequest.receiver_id == user.id
        )
    )
    db.session.commit()
    if result.rowcount:
        flash(t("已取消送給 {name} 的好友邀請", name=user.display_name), "success")
    else:
        flash(t("找不到這個好友邀請"), "error")
    return back_to(user.id)


@bp.post("/users/<int:user_id>/unfriend")
@login_required
def unfriend(user_id):
    user = other_user(user_id)
    low, high = Friendship.pair(g.user.id, user.id)
    result = db.session.execute(
        sa.delete(Friendship).where(
            Friendship.user_low_id == low, Friendship.user_high_id == high
        )
    )
    db.session.commit()
    if result.rowcount:
        flash(t("已刪除好友 {name}", name=user.display_name), "success")
    else:
        flash(t("你和 {name} 不是好友", name=user.display_name), "error")
    return back_to(user.id)


@bp.get("/friends")
@login_required
def friends():
    # Usernames and nicknames are at most 30 characters, so longer input cannot match.
    q = request.args.get("q", "").strip()[:30]
    return render_template(
        "friends.html",
        q=q,
        friends=friends_of(g.user.id),
        received=requests_received_by(g.user.id),
        sent=requests_sent_by(g.user.id),
        results=search_users(q, g.user.id) if q else [],
        relation_of=Relations(g.user.id),
    )
