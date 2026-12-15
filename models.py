
from datetime import datetime

from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin


db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = "user"

    # The same email can be registered under different roles.
    # However, duplicate accounts with the same email and role are not allowed.
    __table_args__ = (
        db.UniqueConstraint(
            "email",
            "role",
            name="uq_user_email_role"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False)

    phone = db.Column(db.String(20))
    location = db.Column(db.String(150))
    address = db.Column(db.String(250))
    preferred_language = db.Column(
        db.String(30),
        default="English"
    )

    profile_photo = db.Column(db.String(255))
    bio = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    # Relationships
    crop_listings = db.relationship(
        "CropListing",
        backref="farmer",
        lazy=True,
        cascade="all, delete-orphan"
    )

    notifications = db.relationship(
        "Notification",
        backref="user",
        lazy=True,
        cascade="all, delete-orphan"
    )


class CropListing(db.Model):
    __tablename__ = "crop_listing"

    id = db.Column(db.Integer, primary_key=True)

    farmer_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    crop_name = db.Column(db.String(100), nullable=False)
    quantity_kg = db.Column(db.Float, nullable=False)
    price_per_kg = db.Column(db.Float, nullable=False)
    location = db.Column(db.String(150), nullable=False)

    status = db.Column(
        db.String(30),
        default="Available"
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    category = db.Column(db.String(50))
    quality_grade = db.Column(db.String(30))
    expected_harvest_date = db.Column(db.Date)
    delivery_option = db.Column(db.String(50))
    description = db.Column(db.Text)
    image_url = db.Column(db.String(500))

    # Relationships
    bookings = db.relationship(
        "Booking",
        backref="crop",
        lazy=True,
        cascade="all, delete-orphan"
    )


class Booking(db.Model):
    __tablename__ = "booking"

    id = db.Column(db.Integer, primary_key=True)

    buyer_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    crop_listing_id = db.Column(
        db.Integer,
        db.ForeignKey("crop_listing.id"),
        nullable=False
    )

    quantity_kg = db.Column(db.Float, nullable=False)

    status = db.Column(
        db.String(30),
        default="Pending"
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    required_date = db.Column(db.Date)
    fulfillment_method = db.Column(db.String(50))
    delivery_address = db.Column(db.String(250))
    buyer_notes = db.Column(db.Text)

    share_contact = db.Column(
        db.Boolean,
        default=False
    )

    # Relationship to the buyer account
    buyer = db.relationship(
        "User",
        foreign_keys=[buyer_id]
    )
    status_history = db.relationship(
        "BookingStatusHistory", backref="booking", cascade="all, delete-orphan",
        lazy=True, order_by="BookingStatusHistory.created_at"
    )
    messages = db.relationship(
        "BookingMessage", backref="booking", cascade="all, delete-orphan",
        lazy=True, order_by="BookingMessage.created_at"
    )
    logistics = db.relationship(
        "BookingLogistics", backref="booking", uselist=False, cascade="all, delete-orphan"
    )


class Notification(db.Model):
    __tablename__ = "notification"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    booking_id = db.Column(
        db.Integer,
        db.ForeignKey("booking.id"),
        nullable=True
    )

    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(50))

    is_read = db.Column(
        db.Boolean,
        default=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )


class WasteListing(db.Model):
    __tablename__ = "waste_listing"

    id = db.Column(db.Integer, primary_key=True)
    listed_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    contact_name = db.Column(db.String(100), nullable=False)
    contact_phone = db.Column(db.String(30), nullable=False)
    location = db.Column(db.String(180), nullable=False)
    waste_type = db.Column(db.String(80), nullable=False)
    quantity_kg = db.Column(db.Float, nullable=False)
    description = db.Column(db.Text)
    exchange_offer = db.Column(db.String(250))
    status = db.Column(db.String(30), default="Available", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class WasteMarketListing(db.Model):
    """Marketplace listings, kept separate from the legacy wet-waste table."""
    __tablename__ = "waste_market_listing"

    id = db.Column(db.Integer, primary_key=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(140), nullable=False)
    category = db.Column(db.String(60), nullable=False)
    description = db.Column(db.Text, nullable=False)
    source_details = db.Column(db.String(250))
    quantity = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(20), nullable=False, default="kg")
    price_per_unit = db.Column(db.Float, nullable=False, default=0)
    location = db.Column(db.String(180), nullable=False)
    image_url = db.Column(db.String(500))
    status = db.Column(db.String(30), nullable=False, default="Available")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    seller = db.relationship("User", foreign_keys=[seller_id])


class WastePurchaseRequest(db.Model):
    __tablename__ = "waste_purchase_request"

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("waste_market_listing.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    requested_quantity = db.Column(db.Float, nullable=False)
    note = db.Column(db.String(500))
    status = db.Column(db.String(30), nullable=False, default="Pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    listing = db.relationship("WasteMarketListing", backref=db.backref("purchase_requests", lazy=True))
    buyer = db.relationship("User", foreign_keys=[buyer_id])


class WasteOrder(db.Model):
    """Confirmed collection orders for the AgroWaste marketplace."""
    __tablename__ = "waste_order"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    receiving_location = db.Column(db.String(250), nullable=False)
    collection_preference = db.Column(db.String(80), nullable=False, default="Supplier pickup")
    customer_note = db.Column(db.String(500))
    status = db.Column(db.String(40), nullable=False, default="Pending")
    total_amount = db.Column(db.Float, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    customer = db.relationship("User", foreign_keys=[customer_id])
    items = db.relationship("WasteOrderItem", backref="order", cascade="all, delete-orphan", lazy=True)


class WasteOrderItem(db.Model):
    __tablename__ = "waste_order_item"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("waste_order.id"), nullable=False)
    listing_id = db.Column(db.Integer, db.ForeignKey("waste_market_listing.id"), nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title_snapshot = db.Column(db.String(140), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(20), nullable=False)
    price_per_unit = db.Column(db.Float, nullable=False)
    line_total = db.Column(db.Float, nullable=False)
    listing = db.relationship("WasteMarketListing")
    supplier = db.relationship("User", foreign_keys=[supplier_id])


class WasteListingImage(db.Model):
    __tablename__ = "waste_listing_image"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("waste_market_listing.id"), nullable=False)
    image_url = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class WasteListingAvailability(db.Model):
    __tablename__ = "waste_listing_availability"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("waste_market_listing.id"), unique=True, nullable=False)
    available_from = db.Column(db.Date)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WasteOrderHistory(db.Model):
    __tablename__ = "waste_order_history"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("waste_order.id"), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey("waste_order_item.id"), nullable=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    status = db.Column(db.String(40), nullable=False)
    note = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    actor = db.relationship("User")


class RewardTransaction(db.Model):
    __tablename__ = "reward_transaction"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey("waste_order.id"), nullable=True)
    points = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(180), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")

WasteMarketListing.images = db.relationship(
    "WasteListingImage", backref="listing", cascade="all, delete-orphan", lazy=True
)
WasteMarketListing.availability = db.relationship(
    "WasteListingAvailability", backref="listing", uselist=False, cascade="all, delete-orphan"
)
WasteOrder.history = db.relationship(
    "WasteOrderHistory", backref="order", cascade="all, delete-orphan", lazy=True, order_by="WasteOrderHistory.created_at"
)


class WasteAccount(UserMixin, db.Model):
    """Independent identity for the standalone Waste Management platform."""
    __tablename__ = "waste_account"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    phone = db.Column(db.String(30))
    location = db.Column(db.String(180))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def get_id(self):
        return f"wm:{self.id}"


class IndependentWasteListing(db.Model):
    """Waste listing owned only by a standalone Waste Management account."""
    __tablename__ = "independent_waste_listing"
    id = db.Column(db.Integer, primary_key=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("waste_account.id"), nullable=False)
    title = db.Column(db.String(140), nullable=False)
    category = db.Column(db.String(60), nullable=False)
    description = db.Column(db.Text, nullable=False)
    quality_condition = db.Column(db.String(160))
    quantity = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(20), nullable=False, default="kg")
    price_per_unit = db.Column(db.Float, nullable=False, default=0)
    location = db.Column(db.String(180), nullable=False)
    image_url = db.Column(db.String(500))
    status = db.Column(db.String(30), nullable=False, default="Available")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    seller = db.relationship("WasteAccount", foreign_keys=[seller_id])


class IndependentWasteRequest(db.Model):
    __tablename__ = "independent_waste_request"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("independent_waste_listing.id"), nullable=False)
    buyer_id = db.Column(db.Integer, db.ForeignKey("waste_account.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    note = db.Column(db.String(500))
    collection_method = db.Column(db.String(80), nullable=False, default="Arrange with supplier")
    collection_location = db.Column(db.String(180))
    agreed_amount = db.Column(db.Float, nullable=False, default=0)
    status = db.Column(db.String(30), nullable=False, default="Pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    listing = db.relationship("IndependentWasteListing", backref=db.backref("requests", lazy=True))
    buyer = db.relationship("WasteAccount", foreign_keys=[buyer_id])


class IndependentWasteImage(db.Model):
    __tablename__ = "independent_waste_image"
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("independent_waste_listing.id"), nullable=False)
    image_url = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

IndependentWasteListing.images = db.relationship(
    "IndependentWasteImage", backref="listing", cascade="all, delete-orphan", lazy=True
)


class BookingStatusHistory(db.Model):
    __tablename__ = "booking_status_history"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.id"), nullable=False, index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    old_status = db.Column(db.String(40))
    new_status = db.Column(db.String(40), nullable=False)
    note = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    actor = db.relationship("User")


class BookingMessage(db.Model):
    __tablename__ = "booking_message"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.id"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    sender = db.relationship("User")


class BookingLogistics(db.Model):
    __tablename__ = "booking_logistics"
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.id"), nullable=False, unique=True)
    delivery_method = db.Column(db.String(60), nullable=False, default="To be arranged")
    delivery_partner_name = db.Column(db.String(100))
    delivery_partner_phone = db.Column(db.String(30))
    pickup_location = db.Column(db.String(250))
    destination = db.Column(db.String(250))
    updated_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = db.relationship("User")

