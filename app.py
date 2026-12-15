import os
import uuid
from werkzeug.utils import secure_filename
from datetime import datetime, date
from functools import wraps
from urllib.parse import urlparse

import pandas as pd
import requests

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, abort, session
)
from flask_login import (
    LoginManager, login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text

from models import (db, User, CropListing, Booking, Notification, WasteListing, WasteMarketListing, WastePurchaseRequest, WasteOrder, WasteOrderItem, WasteListingImage, WasteListingAvailability, WasteOrderHistory, RewardTransaction, WasteAccount, IndependentWasteListing, IndependentWasteRequest, IndependentWasteImage, BookingStatusHistory, BookingMessage, BookingLogistics)


# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)

# A single deployed AgroHub instance should use one shared database URL.
# Local development continues to use SQLite when DATABASE_URL is not set.
secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    # Keep local development convenient, but require a real key in production.
    if os.environ.get("FLASK_ENV", "").lower() == "production":
        raise RuntimeError("Set SECRET_KEY in the production environment.")
    secret_key = "agrohub-local-development-only-change-before-deployment"
app.config["SECRET_KEY"] = secret_key

raw_database_url = os.environ.get("DATABASE_URL", "sqlite:///agrohub.db").strip()
# Some hosting providers still supply the legacy postgres:// scheme.
if raw_database_url.startswith("postgres://"):
    raw_database_url = "postgresql://" + raw_database_url[len("postgres://"):]
app.config["SQLALCHEMY_DATABASE_URI"] = raw_database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}

# Secure cookies are enabled automatically on HTTPS deployments.
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "").lower() in ("1", "true", "yes")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.config["WASTE_UPLOAD_FOLDER"] = os.path.join(app.root_path, "static", "uploads", "waste")
ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to continue."

RESET_TOKEN_MAX_AGE = 30 * 60  # 30 minutes
RESET_TOKEN_SALT = "agrohub-password-reset"


def get_reset_serializer():
    return URLSafeTimedSerializer(app.config["SECRET_KEY"])


SELLER_ROLES = ("farmer", "mandi_trader")
BUYER_ROLES = ("buyer", "mandi_trader")

TRACKING_STAGES = [
    "Booking Pending", "Booking Accepted", "Order Preparation", "Packed",
    "Ready for Delivery", "In Transit", "Delivered", "Completed"
]
RESERVED_STATUSES = tuple(TRACKING_STAGES[1:-1])
LEGACY_STATUS_MAP = {
    "Pending": "Booking Pending", "Accepted": "Booking Accepted",
    "Preparing": "Order Preparation", "Ready for Harvest": "Order Preparation",
    "On Hold": "Booking Pending", "Completed": "Completed"
}

def canonical_booking_status(value):
    return LEGACY_STATUS_MAP.get(value, value)

def add_booking_history(booking, old_status, new_status, note=None):
    db.session.add(BookingStatusHistory(
        booking_id=booking.id, actor_id=current_user.id if current_user.is_authenticated else None,
        old_status=old_status, new_status=new_status, note=note
    ))

def get_booking_logistics(booking):
    if booking.logistics is None:
        booking.logistics = BookingLogistics(
            delivery_method=booking.fulfillment_method or "To be arranged",
            pickup_location=booking.crop.location, destination=booking.delivery_address or "To be confirmed"
        )
        db.session.flush()
    return booking.logistics


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def role_required(*roles):
    def decorator(function):
        @wraps(function)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return function(*args, **kwargs)
        return wrapper
    return decorator


def load_sample_market_prices(period="today", search="", district=""):
    """Load clearly labelled demo market data; not a live or official feed."""
    from datetime import timedelta
    data_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_karnataka_market_prices.csv")
    if not os.path.exists(data_file):
        return []
    try:
        frame = pd.read_csv(data_file, dtype={"date": str})
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.date
        today_date = date.today()
        period = period if period in {"today", "yesterday", "week", "month", "three_months", "six_months", "next_week"} else "today"
        if period == "today":
            frame = frame[frame["date"] == today_date]
        elif period == "yesterday":
            frame = frame[frame["date"] == today_date - timedelta(days=1)]
        elif period == "week":
            frame = frame[(frame["date"] >= today_date - timedelta(days=6)) & (frame["date"] <= today_date)]
        elif period == "month":
            frame = frame[(frame["date"] >= today_date - timedelta(days=29)) & (frame["date"] <= today_date)]
        elif period == "three_months":
            frame = frame[(frame["date"] >= today_date - timedelta(days=89)) & (frame["date"] <= today_date)]
        elif period == "six_months":
            frame = frame[(frame["date"] >= today_date - timedelta(days=182)) & (frame["date"] <= today_date)]
        elif period == "next_week":
            frame = frame[(frame["date"] > today_date) & (frame["date"] <= today_date + timedelta(days=7))]
        if search:
            frame = frame[frame["commodity"].astype(str).str.contains(search, case=False, na=False)]
        if district:
            frame = frame[frame["district"].astype(str).str.contains(district, case=False, na=False)]
        frame = frame.sort_values(["date", "commodity", "market_city"], ascending=[False, True, True])
        frame["date"] = frame["date"].map(lambda value: value.isoformat() if value else "")
        return frame.head(500).fillna("").to_dict("records")
    except Exception:
        return []


def render_page(**context):
    context.setdefault("page", request.endpoint)
    context.setdefault("unread_count", 0)

    if current_user.is_authenticated:
        context["unread_count"] = Notification.query.filter_by(
            user_id=current_user.id,
            is_read=False
        ).count()

    return render_template("page.html", **context)


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def create_notification(user_id, title, message,
                        notification_type="general",
                        booking_id=None):
    notification = Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
        booking_id=booking_id
    )
    db.session.add(notification)


def get_available_quantity(crop):
    reserved = db.session.query(
        db.func.coalesce(db.func.sum(Booking.quantity_kg), 0)
    ).filter(
        Booking.crop_listing_id == crop.id,
        Booking.status.in_(RESERVED_STATUSES)
    ).scalar()

    return max(0, crop.quantity_kg - float(reserved or 0))


def save_crop_image(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Use a JPG, JPEG, PNG or WEBP crop image.")
    folder = os.path.join(app.root_path, "static", "uploads", "crops")
    os.makedirs(folder, exist_ok=True)
    filename = f"crop_{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(folder, filename))
    return f"uploads/crops/{filename}"


def parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def get_booking_or_404(booking_id):
    return Booking.query.get_or_404(booking_id)


def user_can_view_booking(booking):
    return (
        current_user.id == booking.buyer_id
        or current_user.id == booking.crop.farmer_id
    )


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    crops = CropListing.query.filter_by(
        status="Available"
    ).order_by(CropListing.created_at.desc()).limit(6).all()

    public_market_rows = load_sample_market_prices("today")[:10]
    return render_page(
        title="AgroHub",
        crops=crops,
        public_market_rows=public_market_rows
    )


# --------------------------------------------------
# REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        role = request.form.get("role", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        location = request.form.get("location", "").strip()
        address = request.form.get("address", "").strip()
        preferred_language = request.form.get("preferred_language", "English").strip() or "English"

        if not name or not email or not password or not confirm_password:
            flash("Please complete all required fields.", "danger")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
        elif password != confirm_password:
            flash("Password and confirm password do not match.", "danger")
        elif role not in ("farmer", "buyer", "mandi_trader"):
            flash("Please select a valid account type.", "danger")
        elif User.query.filter_by(email=email, role=role).first():
            flash(f"An account with this email already exists for the {role.replace('_', ' ').title()} role.", "danger")
        else:
            user = User(
                name=name,
                email=email,
                password_hash=generate_password_hash(password),
                role=role,
                phone=phone,
                location=location,
                address=address,
                preferred_language=preferred_language
            )
            db.session.add(user)
            try:
                db.session.commit()
                flash("Registration successful. Please log in.", "success")
                return redirect(url_for("login"))
            except IntegrityError:
                db.session.rollback()
                flash("An account with this email and role already exists.", "danger")

    return render_page(title="Create Account")


# --------------------------------------------------
# LOGIN / LOGOUT / PASSWORD RESET
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "").strip().lower()

        if role not in ("farmer", "buyer", "mandi_trader"):
            flash("Please select your account type.", "danger")
        else:
            user = User.query.filter_by(email=email, role=role).first()

            if user and check_password_hash(user.password_hash, password):
                login_user(user)
                next_url = request.args.get("next", "")
                if next_url.startswith("/") and not next_url.startswith("//") and not urlparse(next_url).netloc:
                    return redirect(next_url)
                return redirect(url_for("dashboard"))

            flash("Invalid account type, email or password.", "danger")

    return render_page(title="Login")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        role = request.form.get("role", "").strip().lower()

        # Keep the response generic so the page does not reveal registered emails.
        flash(
            "If an account matches those details, a password-reset link will be printed in the PyCharm terminal.",
            "info"
        )

        if email and role in ("farmer", "buyer", "mandi_trader"):
            user = User.query.filter_by(email=email, role=role).first()
            if user:
                token = get_reset_serializer().dumps({
                    "user_id": user.id,
                    "password_hash": user.password_hash
                }, salt=RESET_TOKEN_SALT)
                reset_url = url_for("reset_password", token=token, _external=True)
                print("\\n[AgroHub password reset link - valid for 30 minutes]")
                print(reset_url)
                print("[Do not share this link.\\n]")

    return render_page(title="Forgot Password")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    serializer = get_reset_serializer()
    try:
        token_data = serializer.loads(
            token,
            salt=RESET_TOKEN_SALT,
            max_age=RESET_TOKEN_MAX_AGE
        )
    except SignatureExpired:
        flash("This password-reset link has expired. Please request a new one.", "danger")
        return redirect(url_for("forgot_password"))
    except BadSignature:
        flash("This password-reset link is invalid. Please request a new one.", "danger")
        return redirect(url_for("forgot_password"))

    user = db.session.get(User, token_data.get("user_id"))
    if not user or user.password_hash != token_data.get("password_hash"):
        flash("This password-reset link is no longer valid. Please request a new one.", "danger")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
        elif password != confirm_password:
            flash("Password and confirm password do not match.", "danger")
        else:
            user.password_hash = generate_password_hash(password)
            db.session.commit()
            flash("Your password has been reset. Please log in.", "success")
            return redirect(url_for("login"))

    return render_page(title="Reset Password")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.route("/dashboard")
@login_required
def dashboard():
    role = current_user.role
    listings = []
    seller_bookings = []
    buyer_bookings = []
    if role == "farmer":
        listings = CropListing.query.filter_by(farmer_id=current_user.id).order_by(CropListing.created_at.desc()).all()
        ids = [c.id for c in listings]
        if ids:
            seller_bookings = Booking.query.filter(Booking.crop_listing_id.in_(ids)).order_by(Booking.created_at.desc()).all()
        active = sum(1 for c in listings if c.status == "Available")
        stats = {
            "active_listings": active,
            "pending_requests": sum(canonical_booking_status(b.status) == "Booking Pending" for b in seller_bookings),
            "accepted_bookings": sum(canonical_booking_status(b.status) == "Booking Accepted" for b in seller_bookings),
            "ready_for_delivery": sum(canonical_booking_status(b.status) == "Ready for Delivery" for b in seller_bookings),
            "completed_bookings": sum(canonical_booking_status(b.status) == "Completed" for b in seller_bookings),
        }
        recent = seller_bookings
    else:
        buyer_bookings = Booking.query.filter_by(buyer_id=current_user.id).order_by(Booking.created_at.desc()).all()
        stats = {
            "pending_requests": sum(canonical_booking_status(b.status) == "Booking Pending" for b in buyer_bookings),
            "accepted_bookings": sum(canonical_booking_status(b.status) == "Booking Accepted" for b in buyer_bookings),
            "orders_in_preparation": sum(canonical_booking_status(b.status) in ("Order Preparation", "Packed") for b in buyer_bookings),
            "ready_for_delivery": sum(canonical_booking_status(b.status) in ("Ready for Delivery", "In Transit", "Delivered") for b in buyer_bookings),
            "completed_bookings": sum(canonical_booking_status(b.status) == "Completed" for b in buyer_bookings),
        }
        recent = buyer_bookings
    market_period = request.args.get("market_period", "today")
    market_search = request.args.get("market_search", "").strip()
    market_district = request.args.get("market_district", "").strip()
    dashboard_market_rows = load_sample_market_prices(market_period, market_search, market_district)
    return render_page(title="Dashboard", stats=stats, listings=listings,
        recent_bookings=recent[:8], seller_bookings=seller_bookings, buyer_bookings=buyer_bookings,
        dashboard_market_rows=dashboard_market_rows, market_period=market_period,
        market_search=market_search, market_district=market_district)


# CROP LISTING
# --------------------------------------------------

@app.route("/add-crop", methods=["GET", "POST"])
@role_required(*SELLER_ROLES)
def add_crop():

    if request.method == "POST":
        try:
            crop_name = request.form.get("crop_name", "").strip()
            quantity = float(request.form.get("quantity_kg", 0))
            price = float(request.form.get("price_per_kg", 0))
            location = request.form.get("location", "").strip()

            if not crop_name or not location:
                raise ValueError

            if quantity <= 0 or price <= 0:
                raise ValueError

            crop = CropListing(
                farmer_id=current_user.id,
                crop_name=crop_name,
                quantity_kg=quantity,
                price_per_kg=price,
                location=location,
                category=request.form.get("category", "").strip(),
                quality_grade=request.form.get("quality_grade", "").strip(),
                expected_harvest_date=parse_date(request.form.get("expected_harvest_date")),
                delivery_option=request.form.get("delivery_option", "").strip(),
                description=request.form.get("description", "").strip(),
                image_url=save_crop_image(request.files.get("crop_image")),
                status="Available"
            )

            db.session.add(crop)
            db.session.commit()

            flash("Your crop has been published.", "success")
            return redirect(url_for("my_listings"))

        except (ValueError, TypeError):
            flash("Enter valid crop details and positive quantities/prices.", "danger")

    return render_page(title="Add Crop")


@app.route("/my-listings")
@role_required(*SELLER_ROLES)
def my_listings():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    status = request.args.get("status", "").strip()

    query = CropListing.query.filter_by(farmer_id=current_user.id)

    if search:
        query = query.filter(
            db.or_(
                CropListing.crop_name.ilike(f"%{search}%"),
                CropListing.location.ilike(f"%{search}%")
            )
        )

    if category:
        query = query.filter_by(category=category)

    if status:
        query = query.filter_by(status=status)

    listings = query.order_by(CropListing.created_at.desc()).all()

    categories = [
        row[0] for row in db.session.query(CropListing.category)
        .filter(
            CropListing.farmer_id == current_user.id,
            CropListing.category.isnot(None),
            CropListing.category != ""
        )
        .distinct()
        .order_by(CropListing.category)
        .all()
    ]

    statuses = [
        row[0] for row in db.session.query(CropListing.status)
        .filter(
            CropListing.farmer_id == current_user.id,
            CropListing.status.isnot(None),
            CropListing.status != ""
        )
        .distinct()
        .order_by(CropListing.status)
        .all()
    ]

    return render_page(
        title="My Crop Listings",
        listings=listings,
        search=search,
        selected_category=category,
        selected_status=status,
        categories=categories,
        statuses=statuses
    )


@app.route("/crop/<int:crop_id>/edit", methods=["GET", "POST"])
@role_required(*SELLER_ROLES)
def edit_crop(crop_id):
    crop = CropListing.query.get_or_404(crop_id)

    if crop.farmer_id != current_user.id:
        abort(403)

    if request.method == "POST":
        try:
            quantity = float(request.form.get("quantity_kg", 0))
            price = float(request.form.get("price_per_kg", 0))

            if quantity <= 0 or price <= 0:
                raise ValueError

            crop.crop_name = request.form.get("crop_name", "").strip()
            crop.quantity_kg = quantity
            crop.price_per_kg = price
            crop.location = request.form.get("location", "").strip()
            crop.category = request.form.get("category", "").strip()
            crop.quality_grade = request.form.get("quality_grade", "").strip()
            crop.expected_harvest_date = parse_date(request.form.get("expected_harvest_date"))
            crop.delivery_option = request.form.get("delivery_option", "").strip()
            crop.description = request.form.get("description", "").strip()
            uploaded_image = request.files.get("crop_image")
            if uploaded_image and uploaded_image.filename:
                crop.image_url = save_crop_image(uploaded_image)

            db.session.commit()
            flash("Crop listing updated.", "success")
            return redirect(url_for("my_listings"))

        except (ValueError, TypeError):
            flash("Please enter valid crop details.", "danger")

    return render_page(title="Edit Crop", crop=crop)


@app.route("/crop/<int:crop_id>/delete", methods=["POST"])
@role_required(*SELLER_ROLES)
def delete_crop(crop_id):
    crop = CropListing.query.get_or_404(crop_id)

    if crop.farmer_id != current_user.id:
        abort(403)

    if crop.bookings:
        flash("This crop has booking records and cannot be deleted.", "danger")
    else:
        db.session.delete(crop)
        db.session.commit()
        flash("Crop listing deleted.", "success")

    return redirect(url_for("my_listings"))


# --------------------------------------------------
# MARKETPLACE
# --------------------------------------------------

@app.route("/smart-match")
@role_required(*BUYER_ROLES)
def smart_match():
    local_location = request.args.get("locality", "").strip() or (current_user.location or "").strip()
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    query = CropListing.query.join(User, CropListing.farmer_id == User.id).filter(
        CropListing.status == "Available", User.role == "farmer", CropListing.farmer_id != current_user.id
    )
    if local_location:
        query = query.filter(CropListing.location.ilike(f"%{local_location}%"))
    else:
        query = query.filter(CropListing.id == -1)
    if search: query = query.filter(CropListing.crop_name.ilike(f"%{search}%"))
    if category: query = query.filter(CropListing.category.ilike(f"%{category}%"))
    crops = query.order_by(CropListing.created_at.desc()).all()
    crop_data = [{"crop": c, "available_quantity": get_available_quantity(c)} for c in crops if get_available_quantity(c) > 0]
    return render_page(title="Smart Local Matching", crops=crops, crop_data=crop_data,
        search=search, district=local_location, selected_category=category, selected_quality="",
        local_location=local_location, local_mode=True)


@app.route("/advance-booking")
@role_required(*BUYER_ROLES)
def advance_booking():
    search = request.args.get("search", "").strip()
    state = request.args.get("state", "").strip()
    district = request.args.get("district", "").strip()
    village = request.args.get("village", "").strip()
    category = request.args.get("category", "").strip()
    min_qty = request.args.get("min_qty", "").strip()
    max_price = request.args.get("max_price", "").strip()
    delivery = request.args.get("delivery", "").strip()
    query = CropListing.query.join(User, CropListing.farmer_id == User.id).filter(
        CropListing.status == "Available", User.role == "farmer", CropListing.farmer_id != current_user.id
    )
    if search: query = query.filter(CropListing.crop_name.ilike(f"%{search}%"))
    for part in (state, district, village):
        if part: query = query.filter(CropListing.location.ilike(f"%{part}%"))
    if category: query = query.filter(CropListing.category.ilike(f"%{category}%"))
    try:
        if min_qty: query = query.filter(CropListing.quantity_kg >= float(min_qty))
        if max_price: query = query.filter(CropListing.price_per_kg <= float(max_price))
    except ValueError:
        flash("Enter valid quantity and price filters.", "warning")
    if delivery: query = query.filter(CropListing.delivery_option.ilike(f"%{delivery}%"))
    crops = query.order_by(CropListing.created_at.desc()).all()
    crop_data = [{"crop": c, "available_quantity": get_available_quantity(c)} for c in crops if get_available_quantity(c) > 0]
    return render_page(title="Advanced Local Booking", crops=crops, crop_data=crop_data,
        search=search, district=district, selected_category=category, selected_quality="",
        state=state, village=village, min_qty=min_qty, max_price=max_price, delivery=delivery, local_mode=False)


@app.route("/crops")
def marketplace():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    district = request.args.get("district", "").strip()

    query = CropListing.query.filter_by(status="Available")
    if current_user.is_authenticated and current_user.role == "mandi_trader":
        query = query.join(User, CropListing.farmer_id == User.id).filter(User.role == "farmer")

    if search:
        query = query.filter(CropListing.crop_name.ilike(f"%{search}%"))
    if category:
        query = query.filter(CropListing.category.ilike(f"%{category}%"))
    if district:
        query = query.filter(CropListing.location.ilike(f"%{district}%"))

    crops = query.order_by(
        CropListing.created_at.desc()
    ).all()

    crop_data = [
        {"crop": crop, "available_quantity": get_available_quantity(crop)}
        for crop in crops if get_available_quantity(crop) > 0
    ]

    # Marketplace is intentionally limited to farmer crop listings.
    if not current_user.is_authenticated:
        return render_template("public_crops.html", crops=crops, crop_data=crop_data,
            search=search, district=district, selected_category=category)
    return render_page(
        title="Marketplace", crops=crops, crop_data=crop_data,
        search=search, district=district, selected_category=category
    )


@app.route("/crop/<int:crop_id>")
def crop_details(crop_id):
    crop = CropListing.query.get_or_404(crop_id)
    available_quantity = get_available_quantity(crop)
    if not current_user.is_authenticated:
        return render_template("public_crop_detail.html", crop=crop, available_quantity=available_quantity)
    return render_page(title="Crop Details", crop=crop, available_quantity=available_quantity)


# --------------------------------------------------
# BOOKING
# --------------------------------------------------

@app.route("/book/<int:crop_id>", methods=["GET", "POST"])
@role_required(*BUYER_ROLES)
def book_crop(crop_id):
    crop = CropListing.query.get_or_404(crop_id)

    if crop.farmer_id == current_user.id:
        flash("You cannot book your own crop.", "warning")
        return redirect(url_for("marketplace"))

    available = get_available_quantity(crop)

    if request.method == "POST":
        try:
            quantity = float(request.form.get("quantity_kg", 0))

            if quantity <= 0 or quantity > available:
                raise ValueError

            booking = Booking(
                buyer_id=current_user.id,
                crop_listing_id=crop.id,
                quantity_kg=quantity,
                status="Booking Pending",
                required_date=parse_date(
                    request.form.get("required_date")
                ),
                fulfillment_method=request.form.get(
                    "fulfillment_method", ""
                ),
                delivery_address=request.form.get(
                    "delivery_address", ""
                ).strip(),
                buyer_notes=request.form.get(
                    "buyer_notes", ""
                ).strip(),
                share_contact=(
                    request.form.get("share_contact") == "on"
                )
            )

            db.session.add(booking)
            db.session.flush()
            add_booking_history(booking, None, "Booking Pending", "Booking request created")
            get_booking_logistics(booking)

            create_notification(
                crop.farmer_id,
                "New booking request",
                f"{current_user.name} requested {quantity:g} kg of {crop.crop_name}.",
                "booking",
                booking.id
            )

            db.session.commit()

            flash("Booking request sent to the farmer.", "success")
            return redirect(url_for("my_bookings"))

        except (ValueError, TypeError):
            flash("Enter a valid quantity within the available stock.", "danger")

    return render_page(
        title="Book Crop",
        crop=crop,
        available_quantity=available
    )


@app.route("/my-bookings")
@role_required(*BUYER_ROLES)
def my_bookings():
    bookings = Booking.query.filter_by(buyer_id=current_user.id).order_by(Booking.created_at.desc()).all()
    return render_page(title="My Bookings", bookings=bookings)


@app.route("/farmer-bookings")
@role_required(*SELLER_ROLES)
def farmer_bookings():
    bookings = Booking.query.join(CropListing).filter(CropListing.farmer_id == current_user.id).order_by(Booking.created_at.desc()).all()
    return render_page(title="Booking Requests", bookings=bookings)


@app.route("/booking/<int:booking_id>/update", methods=["POST"])
@role_required(*SELLER_ROLES)
def update_booking(booking_id):
    booking = get_booking_or_404(booking_id)
    if booking.crop.farmer_id != current_user.id: abort(403)
    old_status = canonical_booking_status(booking.status)
    action = request.form.get("status", "").strip()
    allowed = {
        "Booking Pending": ("Booking Accepted", "Rejected"),
        "Booking Accepted": ("Order Preparation",),
        "Order Preparation": ("Packed",),
        "Packed": ("Ready for Delivery",),
        "Ready for Delivery": ("In Transit", "Delivered"),
        "In Transit": ("Delivered",),
    }
    if action not in allowed.get(old_status, ()):
        flash("This status change is not available at the current stage.", "warning")
        return redirect(url_for("farmer_bookings"))
    if action == "Booking Accepted":
        reserved = db.session.query(db.func.coalesce(db.func.sum(Booking.quantity_kg), 0)).filter(
            Booking.crop_listing_id == booking.crop_listing_id, Booking.id != booking.id,
            Booking.status.in_(RESERVED_STATUSES)
        ).scalar()
        if float(reserved or 0) + booking.quantity_kg > booking.crop.quantity_kg:
            flash("Not enough available stock to accept this booking.", "danger")
            return redirect(url_for("farmer_bookings"))
    booking.status = action
    add_booking_history(booking, old_status, action)
    create_notification(booking.buyer_id, "Booking status updated",
        f"Your {booking.crop.crop_name} booking is now {action}.", "booking", booking.id)
    db.session.commit()
    flash(f"Booking updated to {action}.", "success")
    return redirect(url_for("farmer_bookings"))


@app.route("/booking/<int:booking_id>/confirm-completion", methods=["POST"])
@role_required(*BUYER_ROLES)
def confirm_booking_completion(booking_id):
    booking = get_booking_or_404(booking_id)
    if booking.buyer_id != current_user.id: abort(403)
    old = canonical_booking_status(booking.status)
    if old != "Delivered":
        flash("You can confirm completion after delivery is recorded.", "warning")
        return redirect(url_for("track_booking", booking_id=booking.id))
    booking.status = "Completed"
    add_booking_history(booking, old, "Completed", "Buyer confirmed receipt")
    create_notification(booking.crop.farmer_id, "Order completed",
        f"The buyer confirmed receipt of {booking.crop.crop_name}.", "booking", booking.id)
    db.session.commit()
    return redirect(url_for("track_booking", booking_id=booking.id))


@app.route("/booking/<int:booking_id>/logistics", methods=["POST"])
@login_required
def update_booking_logistics(booking_id):
    booking = get_booking_or_404(booking_id)
    if not user_can_view_booking(booking): abort(403)
    if current_user.id != booking.crop.farmer_id: abort(403)
    logistics = get_booking_logistics(booking)
    logistics.delivery_method = request.form.get("delivery_method", "To be arranged").strip()
    logistics.delivery_partner_name = request.form.get("delivery_partner_name", "").strip() or None
    logistics.delivery_partner_phone = request.form.get("delivery_partner_phone", "").strip() or None
    logistics.pickup_location = request.form.get("pickup_location", booking.crop.location).strip()
    logistics.destination = request.form.get("destination", booking.delivery_address or "").strip()
    logistics.updated_by_id = current_user.id
    booking.fulfillment_method = logistics.delivery_method
    db.session.commit()
    flash("Delivery arrangement saved for this booking.", "success")
    return redirect(url_for("track_booking", booking_id=booking.id))


@app.route("/booking/<int:booking_id>/message", methods=["POST"])
@login_required
def send_booking_message(booking_id):
    booking = get_booking_or_404(booking_id)
    if not user_can_view_booking(booking): abort(403)
    message = request.form.get("message", "").strip()
    if not message or len(message) > 4000:
        flash("Enter a message up to 4,000 characters.", "warning")
    else:
        db.session.add(BookingMessage(booking_id=booking.id, sender_id=current_user.id, message=message))
        recipient_id = booking.buyer_id if current_user.id == booking.crop.farmer_id else booking.crop.farmer_id
        create_notification(recipient_id, "New booking message", f"{current_user.name} sent a message about {booking.crop.crop_name}.", "message", booking.id)
        db.session.commit()
    return redirect(url_for("track_booking", booking_id=booking.id) + "#conversation")


@app.route("/booking/<int:booking_id>/track")
@login_required
def track_booking(booking_id):
    booking = get_booking_or_404(booking_id)
    if not user_can_view_booking(booking): abort(403)
    booking.status = canonical_booking_status(booking.status)
    logistics = get_booking_logistics(booking)
    db.session.commit()
    show_buyer_contact = current_user.id == booking.crop.farmer_id and booking.share_contact
    show_farmer_contact = current_user.id == booking.buyer_id and booking.status != "Booking Pending"
    return render_page(title="Booking Tracking", booking=booking, tracking_stages=TRACKING_STAGES,
        logistics=logistics, show_buyer_contact=show_buyer_contact, show_farmer_contact=show_farmer_contact)


# --------------------------------------------------
# NOTIFICATIONS
# --------------------------------------------------

@app.route("/notifications")
@login_required
def notifications():
    items = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc()).all()

    return render_page(
        title="Notifications",
        items=items
    )


@app.route("/notification/<int:notification_id>")
@login_required
def open_notification(notification_id):
    notification = Notification.query.get_or_404(notification_id)
    if notification.user_id != current_user.id:
        abort(403)
    if not notification.is_read:
        notification.is_read = True
        db.session.commit()
    if notification.booking_id:
        return redirect(url_for("track_booking", booking_id=notification.booking_id))
    return redirect(url_for("notifications"))


@app.route("/notification/<int:notification_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notification_id):
    notification = Notification.query.get_or_404(notification_id)

    if notification.user_id != current_user.id:
        abort(403)

    notification.is_read = True
    db.session.commit()

    return redirect(url_for("notifications"))


@app.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    Notification.query.filter_by(
        user_id=current_user.id,
        is_read=False
    ).update({"is_read": True})

    db.session.commit()
    flash("All notifications marked as read.", "success")

    return redirect(url_for("notifications"))


# --------------------------------------------------
# PROFILE AND PASSWORD
# --------------------------------------------------

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        current_user.name = request.form.get(
            "name", current_user.name
        ).strip()

        current_user.phone = request.form.get(
            "phone", ""
        ).strip()

        current_user.location = request.form.get(
            "location", ""
        ).strip()
        current_user.address = request.form.get("address", "").strip()
        current_user.preferred_language = request.form.get(
            "preferred_language", "English"
        ).strip() or "English"

        current_user.bio = request.form.get(
            "bio", ""
        ).strip()

        db.session.commit()
        flash("Profile updated successfully.", "success")

    return render_page(title="Profile")


@app.route("/change-password", methods=["POST"])
@login_required
def change_password():
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not check_password_hash(
        current_user.password_hash, current_password
    ):
        flash("Your current password is incorrect.", "danger")

    elif len(new_password) < 8:
        flash("New password must contain at least 8 characters.", "danger")

    elif new_password != confirm_password:
        flash("New passwords do not match.", "danger")

    else:
        current_user.password_hash = generate_password_hash(new_password)
        db.session.commit()
        flash("Password changed successfully.", "success")

    return redirect(url_for("profile"))


# --------------------------------------------------
# MARKET PRICES
# --------------------------------------------------

@app.route("/market-price-insights")
def market_price_insights():
    """Standalone market-price insights, separate from crop listings."""
    period = request.args.get("period", "today")
    search = request.args.get("search", "").strip()
    district = request.args.get("district", "").strip()
    sample_market_prices = load_sample_market_prices(period, search, district)
    if not current_user.is_authenticated:
        return render_template("market_prices_public.html",
            sample_market_prices=sample_market_prices, period=period,
            search=search, district=district)
    return render_page(title="Market Price Insights",
        sample_market_prices=sample_market_prices, period=period,
        search=search, district=district)


@app.route("/price-intelligence")
def price_intelligence():
    """Backward-compatible route to the standalone insights page."""
    return redirect(url_for("market_price_insights", **request.args))


# --------------------------------------------------
# WEATHER
# --------------------------------------------------

@app.route("/weather", methods=["GET", "POST"])
@login_required
def weather():
    city = request.values.get("city", "Bengaluru").strip()
    weather_data = None
    forecast = None
    weather_error = None

    try:
        geo_response = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={
                "name": city,
                "count": 1,
                "language": "en",
                "format": "json"
            },
            timeout=10
        )
        geo_response.raise_for_status()

        locations = geo_response.json().get("results", [])

        if not locations:
            raise ValueError("Location not found.")

        place = locations[0]

        weather_response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": (
                    "temperature_2m,relative_humidity_2m,"
                    "apparent_temperature,is_day,precipitation,"
                    "weather_code,wind_speed_10m"
                ),
                "daily": (
                    "weather_code,temperature_2m_max,"
                    "temperature_2m_min,precipitation_probability_max"
                ),
                "timezone": "auto",
                "forecast_days": 7
            },
            timeout=10
        )
        weather_response.raise_for_status()

        result = weather_response.json()
        weather_data = result.get("current")
        forecast = result.get("daily")

    except (requests.RequestException, ValueError, KeyError):
        weather_error = (
            "Weather information is currently unavailable. "
            "Please check the city name or try again."
        )

    return render_page(
        title="Weather",
        city=city,
        weather_data=weather_data,
        forecast=forecast,
        weather_error=weather_error
    )


# --------------------------------------------------
# --------------------------------------------------
# INDEPENDENT WASTE MANAGEMENT PLATFORM
# --------------------------------------------------

WASTE_CATEGORIES = [
    "Organic waste", "Vegetable waste", "Fruit waste", "Crop residues",
    "Dry leaves", "Rice husk", "Straw", "Agricultural residue",
    "Plastic / packaging", "Paper / cardboard", "Metal / scrap",
    "Glass", "Textile / fabric", "E-waste (authorized recyclers only)",
    "Other recyclable material"
]
WASTE_UNITS = ["kg", "tonne", "bags", "pieces", "bundles"]
WASTE_STATUSES = ("Pending", "Accepted", "Rejected", "In Progress", "Completed")


def get_waste_account():
    account_id = session.get("wm_account_id")
    return db.session.get(WasteAccount, account_id) if account_id else None


def waste_login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if get_waste_account() is None:
            return redirect(url_for("waste_login", next=request.path))
        return function(*args, **kwargs)
    return wrapper


@app.route("/waste-management")
def waste_management():
    listings = IndependentWasteListing.query.filter_by(status="Available").order_by(
        IndependentWasteListing.created_at.desc()
    ).limit(6).all()
    return render_template("waste_home.html", listings=listings)


@app.route("/waste-management/register", methods=["GET", "POST"])
def waste_register():
    if get_waste_account():
        return redirect(url_for("waste_dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        phone = request.form.get("phone", "").strip()
        location = request.form.get("location", "").strip()
        if not name or not email or not password:
            flash("Complete the required fields.", "danger")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
        elif password != confirm:
            flash("The passwords do not match.", "danger")
        elif WasteAccount.query.filter_by(email=email).first():
            flash("A Waste Management account already exists for this email.", "danger")
        else:
            account = WasteAccount(name=name, email=email,
                password_hash=generate_password_hash(password), phone=phone, location=location)
            db.session.add(account)
            db.session.commit()
            session["wm_account_id"] = account.id
            flash("Your separate Waste Management account is ready.", "success")
            return redirect(url_for("waste_dashboard"))
    return render_template("waste_auth.html", mode="register")


@app.route("/waste-management/login", methods=["GET", "POST"])
def waste_login():
    if get_waste_account():
        return redirect(url_for("waste_dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        account = WasteAccount.query.filter_by(email=email).first()
        if account and check_password_hash(account.password_hash, password):
            session["wm_account_id"] = account.id
            next_url = request.args.get("next", "")
            if next_url.startswith("/") and not next_url.startswith("//") and not urlparse(next_url).netloc:
                return redirect(next_url)
            return redirect(url_for("waste_dashboard"))
        flash("Invalid Waste Management email or password.", "danger")
    return render_template("waste_auth.html", mode="login")


@app.route("/waste-management/logout")
def waste_logout():
    session.pop("wm_account_id", None)
    flash("You have signed out of Waste Management.", "info")
    return redirect(url_for("waste_management"))


@app.route("/waste-management/dashboard")
@waste_login_required
def waste_dashboard():
    account = get_waste_account()
    today = date.today()
    my_listings = IndependentWasteListing.query.filter_by(seller_id=account.id).order_by(IndependentWasteListing.created_at.desc()).all()
    sent = IndependentWasteRequest.query.filter_by(buyer_id=account.id).order_by(IndependentWasteRequest.created_at.desc()).all()
    received = IndependentWasteRequest.query.join(IndependentWasteListing).filter(IndependentWasteListing.seller_id == account.id).order_by(IndependentWasteRequest.created_at.desc()).all()
    return render_template("waste_dashboard.html", account=account, listings=my_listings, sent=sent, received=received,
        todays_listings=sum(1 for x in my_listings if x.created_at and x.created_at.date() == today),
        requests_sent_today=sum(1 for x in sent if x.created_at and x.created_at.date() == today),
        requests_received_count=len(received), active_orders=sum(1 for x in sent if x.status in ("Accepted", "In Progress")),
        recent_listings=my_listings[:5], recent_sent=sent[:5], recent_received=received[:5])


@app.route("/waste-management/my-listings")
@waste_login_required
def waste_my_listings():
    account = get_waste_account()
    listings = IndependentWasteListing.query.filter_by(seller_id=account.id).order_by(IndependentWasteListing.created_at.desc()).all()
    return render_template("waste_listings.html", listings=listings, categories=WASTE_CATEGORIES, selected_category="", search="", account=account, own_listings=True)


@app.route("/waste-management/my-orders")
@waste_login_required
def waste_my_orders():
    account = get_waste_account()
    sent = IndependentWasteRequest.query.filter_by(buyer_id=account.id).filter(IndependentWasteRequest.status.in_(("Accepted", "In Progress", "Completed"))).order_by(IndependentWasteRequest.created_at.desc()).all()
    return render_template("waste_requests.html", sent=sent, received=[], account=account, page_title="My Orders")


@app.route("/waste-management/requests-sent")
@waste_login_required
def waste_requests_sent():
    account = get_waste_account()
    sent = IndependentWasteRequest.query.filter_by(buyer_id=account.id).order_by(IndependentWasteRequest.created_at.desc()).all()
    return render_template("waste_requests.html", sent=sent, received=[], account=account, page_title="Requests Sent")


@app.route("/waste-management/requests-received")
@waste_login_required
def waste_requests_received():
    account = get_waste_account()
    received = IndependentWasteRequest.query.join(IndependentWasteListing).filter(IndependentWasteListing.seller_id == account.id).order_by(IndependentWasteRequest.created_at.desc()).all()
    return render_template("waste_requests.html", sent=[], received=received, account=account, page_title="Requests Received")


@app.route("/waste-management/profile", methods=["GET", "POST"])
@waste_login_required
def waste_profile():
    account = get_waste_account()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Name is required.", "danger")
        else:
            account.name = name[:100]
            account.phone = request.form.get("phone", "").strip()[:30]
            account.location = request.form.get("location", "").strip()[:180]
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("waste_profile"))
    return render_template("waste_profile.html", account=account)


@app.route("/waste-management/listings")
def waste_listings():
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    query = IndependentWasteListing.query.filter_by(status="Available")
    if category in WASTE_CATEGORIES:
        query = query.filter_by(category=category)
    if search:
        term = f"%{search}%"
        query = query.filter(db.or_(IndependentWasteListing.title.ilike(term), IndependentWasteListing.location.ilike(term), IndependentWasteListing.description.ilike(term)))
    listings = query.order_by(IndependentWasteListing.created_at.desc()).all()
    return render_template("waste_listings.html", listings=listings, categories=WASTE_CATEGORIES, selected_category=category, search=search, account=get_waste_account())


@app.route("/waste-management/listings/new", methods=["GET", "POST"])
@waste_login_required
def waste_listing_new():
    account = get_waste_account()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        unit = request.form.get("unit", "kg").strip()
        try:
            quantity = float(request.form.get("quantity", "0"))
            price = float(request.form.get("price_per_unit", "0"))
        except (TypeError, ValueError):
            quantity, price = 0, -1
        image_url = request.form.get("image_url", "").strip()
        uploaded_files = [f for f in request.files.getlist("images") if f and f.filename]
        if len(uploaded_files) > 6:
            flash("Upload up to six images for one listing.", "danger")
            return render_template("waste_listing_form.html", categories=WASTE_CATEGORIES, units=WASTE_UNITS)
        saved_image_urls = []
        for uploaded in uploaded_files:
            safe_name = secure_filename(uploaded.filename)
            extension = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
            if extension not in ALLOWED_IMAGE_EXTENSIONS:
                flash("Upload JPG, PNG or WEBP images only.", "danger")
                return render_template("waste_listing_form.html", categories=WASTE_CATEGORIES, units=WASTE_UNITS)
            os.makedirs(app.config["WASTE_UPLOAD_FOLDER"], exist_ok=True)
            filename = f"wm_{uuid.uuid4().hex}.{extension}"
            uploaded.save(os.path.join(app.config["WASTE_UPLOAD_FOLDER"], filename))
            saved_image_urls.append(url_for("static", filename=f"uploads/waste/{filename}"))
        if saved_image_urls:
            image_url = saved_image_urls[0]
        if not title or not description or not location or category not in WASTE_CATEGORIES:
            flash("Complete the listing name, category, description and location.", "danger")
        elif quantity <= 0 or price < 0 or unit not in WASTE_UNITS or len(image_url) > 500 or (image_url and not image_url.lower().startswith(("http://", "https://", "/static/"))):
            flash("Enter valid quantity, unit, price and image URL values.", "danger")
        else:
            listing = IndependentWasteListing(seller_id=account.id, title=title[:140], category=category,
                description=description[:2000], quality_condition=request.form.get("quality_condition", "").strip()[:160],
                quantity=quantity, unit=unit, price_per_unit=price,
                location=location[:180], image_url=image_url or None)
            db.session.add(listing)
            db.session.flush()
            for photo_url in saved_image_urls:
                db.session.add(IndependentWasteImage(listing_id=listing.id, image_url=photo_url))
            db.session.commit()
            flash("Your waste listing is now available to the Waste Management community.", "success")
            return redirect(url_for("waste_dashboard"))
    return render_template("waste_listing_form.html", categories=WASTE_CATEGORIES, units=WASTE_UNITS)


@app.route("/waste-management/request/<int:listing_id>", methods=["POST"])
@waste_login_required
def waste_request_create(listing_id):
    account = get_waste_account()
    listing = IndependentWasteListing.query.get_or_404(listing_id)
    try:
        quantity = float(request.form.get("quantity", "0"))
        agreed_amount = float(request.form.get("agreed_amount", str(listing.price_per_unit)))
    except (TypeError, ValueError):
        quantity, agreed_amount = 0, -1
    if listing.seller_id == account.id:
        flash("You cannot request your own listing.", "warning")
    elif listing.status != "Available" or quantity <= 0 or quantity > listing.quantity or agreed_amount < 0:
        flash("Check the available quantity and agreed amount.", "danger")
    elif IndependentWasteRequest.query.filter_by(listing_id=listing.id, buyer_id=account.id, status="Pending").first():
        flash("You already have a pending request for this listing.", "info")
    else:
        item = IndependentWasteRequest(listing_id=listing.id, buyer_id=account.id, quantity=quantity,
            note=request.form.get("note", "").strip()[:500],
            collection_method=request.form.get("collection_method", "Arrange with supplier"),
            collection_location=request.form.get("collection_location", "").strip()[:180],
            agreed_amount=agreed_amount)
        db.session.add(item)
        db.session.commit()
        flash("Your request has been sent to the supplier.", "success")
    return redirect(url_for("waste_listings"))


@app.route("/waste-management/requests")
@waste_login_required
def waste_requests():
    account = get_waste_account()
    sent = IndependentWasteRequest.query.filter_by(buyer_id=account.id).order_by(IndependentWasteRequest.created_at.desc()).all()
    received = IndependentWasteRequest.query.join(IndependentWasteListing).filter(IndependentWasteListing.seller_id == account.id).order_by(IndependentWasteRequest.created_at.desc()).all()
    return render_template("waste_requests.html", sent=sent, received=received, account=account)


@app.route("/waste-management/request/<int:request_id>/status", methods=["POST"])
@waste_login_required
def waste_request_update(request_id):
    account = get_waste_account()
    item = IndependentWasteRequest.query.get_or_404(request_id)
    if item.listing.seller_id != account.id:
        abort(403)
    status = request.form.get("status", "")
    if status not in WASTE_STATUSES:
        abort(400)
    if item.status in ("Rejected", "Completed"):
        flash("This request is already closed.", "info")
    elif status == "Accepted" and item.status == "Pending":
        if item.listing.status != "Available" or item.listing.quantity < item.quantity:
            flash("There is no longer enough available quantity to accept this request.", "danger")
        else:
            item.listing.quantity = round(item.listing.quantity - item.quantity, 3)
            if item.listing.quantity <= 0:
                item.listing.status = "Unavailable"
            item.status = status
            db.session.commit()
            flash("Request accepted. Contact the requester to confirm pickup or delivery.", "success")
    else:
        if status == "Rejected" and item.status in ("Accepted", "In Progress"):
            item.listing.quantity = round(item.listing.quantity + item.quantity, 3)
            item.listing.status = "Available"
        item.status = status
        db.session.commit()
        flash("Request status updated. Coordinate collection or delivery with the other user.", "success")
    return redirect(url_for("waste_requests"))


# --------------------------------------------------
# ERROR PAGES
# --------------------------------------------------

@app.errorhandler(403)
def forbidden(error):
    return "You do not have permission to access this page.", 403


@app.errorhandler(404)
def not_found(error):
    return "The requested page was not found.", 404


# --------------------------------------------------
# DATABASE INITIALIZATION
# --------------------------------------------------

with app.app_context():
    db.create_all()
    # Additive SQLite migration: add the optional crop image path without replacing records.
    try:
        columns = [row[1] for row in db.session.execute(text("PRAGMA table_info(crop_listing)")).all()]
        if "image_url" not in columns:
            db.session.execute(text("ALTER TABLE crop_listing ADD COLUMN image_url VARCHAR(500)"))
    except Exception:
        db.session.rollback()
    # Normalize legacy status labels while retaining every booking row.
    for old_status, new_status in LEGACY_STATUS_MAP.items():
        Booking.query.filter_by(status=old_status).update({"status": new_status}, synchronize_session=False)
    db.session.flush()
    # Seed an initial timeline entry for legacy bookings that predate tracking history.
    for booking in Booking.query.all():
        if not booking.status_history:
            db.session.add(BookingStatusHistory(booking_id=booking.id, old_status=None,
                new_status=canonical_booking_status(booking.status), note="Existing booking imported into tracking history"))
    db.session.commit()


if __name__ == "__main__":
    app.run(debug=True)

