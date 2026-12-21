from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import deferred

db = SQLAlchemy()

# Self-reported price per person; the key is stored in Restaurant.price_level.
PRICE_LEVELS = {1: "每人 150 元以下", 2: "每人 150–300 元", 3: "每人 300 元以上"}

# Who can see a restaurant besides its owner (see Restaurant.visibility).
VISIBILITY_LABELS = {"private": "私人", "friends": "好友可見", "public": "公開"}


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    nickname = db.Column(db.String(30), nullable=False, default="")
    bio = db.Column(db.String(200), nullable=False, default="")
    # WebP bytes made by users.make_avatar; only loaded when a page needs it.
    avatar = deferred(db.Column(db.LargeBinary))

    @property
    def display_name(self):
        return self.nickname or self.username

    @property
    def has_avatar(self):
        return self.avatar is not None


class Restaurant(db.Model):
    """One table serves both the personal and the public database.

    - personal database: rows whose user_id is the current user
    - public database:   rows whose is_public is True (visible to everyone)

    A row that is not public but has friends_only set is visible to the owner's
    friends (see Friendship). Use the `visibility` property to
    read or change the two columns together.
    """

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    name = db.Column(db.String(50), nullable=False)
    address = db.Column(db.String(200), nullable=False, default="")
    category = db.Column(db.String(30), nullable=False, default="")
    note = db.Column(db.String(200), nullable=False, default="")
    is_public = db.Column(db.Boolean, nullable=False, default=False)
    # Nullable so add_missing_columns can add it to an older database, where
    # existing rows get NULL and so keep their old private / public meaning.
    friends_only = db.Column(db.Boolean)
    # A key of PRICE_LEVELS, or None when the user did not choose one.
    price_level = db.Column(db.Integer)
    # Optional coordinates, filled from the browser's "use my location" button.
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    # Set when this row is a private copy saved from a public restaurant.
    source_id = db.Column(db.Integer, db.ForeignKey("restaurant.id"))

    owner = db.relationship("User", foreign_keys=[user_id])
    menu_items = db.relationship(
        "MenuItem",
        cascade="all, delete-orphan",
        order_by="MenuItem.id",
    )
    reviews = db.relationship(
        "Review",
        cascade="all, delete-orphan",
        order_by="Review.id",
    )
    favorites = db.relationship("Favorite", cascade="all, delete-orphan")
    dislikes = db.relationship("Dislike", cascade="all, delete-orphan")

    @property
    def visibility(self):
        """One of the keys of VISIBILITY_LABELS. Public wins over friends_only."""
        if self.is_public:
            return "public"
        return "friends" if self.friends_only else "private"

    @visibility.setter
    def visibility(self, value):
        if value not in VISIBILITY_LABELS:
            raise ValueError(f"unknown visibility: {value}")
        self.is_public = value == "public"
        self.friends_only = value == "friends"


class MenuItem(db.Model):
    """A dish and its price. A restaurant can have any number of them."""

    id = db.Column(db.Integer, primary_key=True)
    restaurant_id = db.Column(
        db.Integer, db.ForeignKey("restaurant.id"), nullable=False
    )
    name = db.Column(db.String(50), nullable=False)
    price = db.Column(db.Integer)  # None means the price was left blank


class Review(db.Model):
    """One user's 1-5 star rating (and optional comment) for a restaurant."""

    __table_args__ = (
        db.UniqueConstraint("restaurant_id", "user_id"),
        db.CheckConstraint("stars BETWEEN 1 AND 5"),
    )

    id = db.Column(db.Integer, primary_key=True)
    restaurant_id = db.Column(
        db.Integer, db.ForeignKey("restaurant.id"), nullable=False
    )
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    stars = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(200), nullable=False, default="")

    user = db.relationship("User", foreign_keys=[user_id])


class Favorite(db.Model):
    """A restaurant a user bookmarked (their own or someone else's public one)."""

    __table_args__ = (db.UniqueConstraint("user_id", "restaurant_id"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    restaurant_id = db.Column(
        db.Integer, db.ForeignKey("restaurant.id"), nullable=False
    )


class Dislike(db.Model):
    """A restaurant a user swiped away on the home page.

    It is not recommended to that user again; the restaurant itself is untouched.
    """

    __table_args__ = (db.UniqueConstraint("user_id", "restaurant_id"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    restaurant_id = db.Column(
        db.Integer, db.ForeignKey("restaurant.id"), nullable=False
    )


class FriendRequest(db.Model):
    """A pending friend request from sender_id to receiver_id.

    Only pending requests are stored: accepting turns it into a Friendship,
    and declining or cancelling deletes it. A request never grants access.
    """

    __table_args__ = (
        db.UniqueConstraint("sender_id", "receiver_id"),
        db.CheckConstraint("sender_id != receiver_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)


class Friendship(db.Model):
    """Two users who are friends. Friendship is symmetric, so each pair is
    stored once with the smaller id first; the constraints then rule out
    befriending yourself and a second row for the same pair in either order.
    Build rows with Friendship.of(a, b) so the order is always right.
    """

    __table_args__ = (
        db.UniqueConstraint("user_low_id", "user_high_id"),
        db.CheckConstraint("user_low_id < user_high_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_low_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    user_high_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    @staticmethod
    def pair(user_id, other_id):
        """The two ids in the order they are stored."""
        return min(user_id, other_id), max(user_id, other_id)

    @classmethod
    def of(cls, user_id, other_id):
        low, high = cls.pair(user_id, other_id)
        return cls(user_low_id=low, user_high_id=high)
