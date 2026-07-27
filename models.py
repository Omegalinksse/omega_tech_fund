from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime, timezone
import string
import random

db = SQLAlchemy()

def generate_ref_code():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))

def get_utc_now():
    return datetime.now(timezone.utc)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    
    referral_code = db.Column(db.String(10), unique=True, default=generate_ref_code)
    referred_by = db.Column(db.String(10), nullable=True)
    has_paid_referral_bonus = db.Column(db.Boolean, default=False)  # Prevents paying duplicate bonus
    
    wallet_balance = db.Column(db.Float, default=500.0)  # ₦500 Sign-up bonus
    signup_bonus = db.Column(db.Float, default=500.0)
    has_purchased_plan = db.Column(db.Boolean, default=False)  # Lock withdrawal until plan active
    is_admin = db.Column(db.Boolean, default=False)
    is_blocked = db.Column(db.Boolean, default=False)  # Account suspension flag
    
    # Track last daily bonus claim
    last_daily_claim = db.Column(db.DateTime, nullable=True)

    # Bank detail attributes for Paystack Automated Transfers
    bank_code = db.Column(db.String(10), nullable=True)
    bank_name = db.Column(db.String(100), nullable=True)
    account_number = db.Column(db.String(20), nullable=True)
    account_name = db.Column(db.String(100), nullable=True)
    recipient_code = db.Column(db.String(100), nullable=True)
    
    created_at = db.Column(db.DateTime, default=get_utc_now)

    # Relationships
    user_plans = db.relationship('UserPlan', backref='user', lazy=True, cascade="all, delete-orphan")
    transactions = db.relationship('Transaction', backref='user', lazy=True, cascade="all, delete-orphan")
    password_tickets = db.relationship('PasswordResetTicket', backref='user', lazy=True, cascade="all, delete-orphan")

class InvestmentPlan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    price = db.Column(db.Float, nullable=False)
    daily_income = db.Column(db.Float, nullable=False)
    duration_days = db.Column(db.Integer, default=32)

class UserPlan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey('investment_plan.id'), nullable=False)
    days_completed = db.Column(db.Integer, default=0)
    last_payout = db.Column(db.DateTime, default=get_utc_now)
    is_active = db.Column(db.Boolean, default=True)

    plan = db.relationship('InvestmentPlan', backref='user_plans', lazy=True)

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    tx_type = db.Column(db.String(30), nullable=False)  # deposit, withdrawal, yield, referral, daily_bonus
    amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, success, failed
    reference = db.Column(db.String(100), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=get_utc_now)

class PasswordResetTicket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    new_password_hash = db.Column(db.String(256), nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, approved, rejected
    created_at = db.Column(db.DateTime, default=get_utc_now)
