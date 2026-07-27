from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config
from models import db, User, InvestmentPlan, UserPlan, Transaction, PasswordResetTicket
from paystack_handler import PaystackService
from datetime import datetime, timedelta, timezone
import threading
import time
import uuid
import requests

# --- 1. INITIALIZE FLASK APP & EXTENSIONS ---
app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Bank mapping dictionary for Paystack/Flutterwave
BANK_NAMES = {
    "999992": "OPay Digital Services",
    "999991": "PalmPay",
    "058": "Guaranty Trust Bank (GTB)",
    "011": "First Bank of Nigeria",
    "057": "Zenith Bank",
    "033": "United Bank for Africa (UBA)",
    "035": "Wema Bank (ALAT)",
    "50211": "Kuda Bank",
    "50515": "Moniepoint Microfinance Bank",
    "214": "FCMB",
    "070": "Fidelity Bank",
    "032": "Union Bank",
    "044": "Access Bank"
}

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- 2. 24-HOUR AUTOMATED YIELD ENGINE ---
def run_daily_yield_engine():
    with app.app_context():
        now = datetime.now(timezone.utc)
        active_plans = UserPlan.query.filter_by(is_active=True).all()
        for up in active_plans:
            last_payout = up.last_payout.replace(tzinfo=timezone.utc) if up.last_payout.tzinfo is None else up.last_payout
            if now >= last_payout + timedelta(hours=24):
                plan = InvestmentPlan.query.get(up.plan_id)
                user = User.query.get(up.user_id)
                if plan and user and up.days_completed < plan.duration_days:
                    user.wallet_balance += plan.daily_income
                    up.days_completed += 1
                    up.last_payout = now
                    if up.days_completed >= plan.duration_days:
                        up.is_active = False
                    
                    tx = Transaction(
                        user_id=user.id,
                        tx_type='yield',
                        amount=plan.daily_income,
                        status='success',
                        reference=f"YIELD-{uuid.uuid4().hex[:10]}"
                    )
                    db.session.add(tx)
        db.session.commit()

def start_scheduler():
    def loop():
        while True:
            run_daily_yield_engine()
            time.sleep(3600)  # Checks hourly
    t = threading.Thread(target=loop, daemon=True)
    t.start()

# --- 3. INITIALIZE INVESTMENT PLANS & ADMIN ---
def seed_database():
    if not InvestmentPlan.query.first():
        plans_data = [
            ("Omega 1", 3000, 960, 32),
            ("Omega 2", 5000, 1600, 32),
            ("Omega 3", 10000, 3200, 32),
            ("Omega 4", 20000, 6400, 32),
            ("Omega 5", 40000, 12800, 32),
            ("Omega 6", 50000, 16000, 32),
            ("Omega 7", 80000, 25600, 32),
            ("Omega 8", 150000, 48000, 32),
            ("Omega 9", 300000, 96000, 32),
            ("Omega 10", 500000, 160000, 32),
            ("Omega 11", 1000000, 320000, 32),
        ]
        for name, price, daily, duration in plans_data:
            db.session.add(InvestmentPlan(name=name, price=price, daily_income=daily, duration_days=duration))
        db.session.commit()

    if not User.query.filter_by(email="admin@omegatech.com").first():
        admin = User(
            full_name="Omega Tech Admin",
            email="admin@omegatech.com",
            phone="00000000000",
            password_hash=generate_password_hash("AdminSecret2026!", method='scrypt'),
            is_admin=True,
            wallet_balance=0.0
        )
        db.session.add(admin)
        db.session.commit()

# --- AUTOMATIC INITIALIZATION FOR PRODUCTION (GUNICORN / RENDER) ---
with app.app_context():
    db.create_all()
    seed_database()

start_scheduler()

# --- 4. AUTHORIZATION & MAIN NAVIGATION ROUTES ---

@app.route('/')
def home():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        referred_by = request.form.get('referred_by', '').strip()

        if not full_name or not email or not phone or not password:
            flash('All fields are required!', 'danger')
            return render_template('register.html', ref=referred_by)

        if password != confirm_password:
            flash('Passwords do not match!', 'danger')
            return render_template('register.html', ref=referred_by)

        if User.query.filter_by(email=email).first():
            flash('Email already registered! Please log in.', 'danger')
            return redirect(url_for('login'))

        if User.query.filter_by(phone=phone).first():
            flash('Phone number already registered!', 'danger')
            return render_template('register.html', ref=referred_by)

        hashed_password = generate_password_hash(password, method='scrypt')

        new_user = User(
            full_name=full_name,
            email=email,
            phone=phone,
            password_hash=hashed_password,
            referred_by=referred_by if referred_by else None,
            wallet_balance=500.0,
            signup_bonus=500.0
        )
        
        try:
            db.session.add(new_user)
            db.session.commit()
            flash('Registration successful! ₦500 Bonus added to your wallet. Please log in.', 'success')
            return redirect(url_for('login'))
        except Exception:
            db.session.rollback()
            flash('An error occurred during registration. Please try again.', 'danger')
            return render_template('register.html', ref=referred_by)

    ref = request.args.get('ref', '')
    return render_template('register.html', ref=ref)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('admin_dashboard' if current_user.is_admin else 'dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Please fill in both email and password.', 'danger')
            return render_template('login.html')

        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password_hash, password):
            if getattr(user, 'is_blocked', False):
                flash('Your account has been suspended. Please contact support.', 'danger')
                return render_template('login.html')
                
            login_user(user, remember=True)
            flash(f'Welcome back, {user.full_name}!', 'success')
            return redirect(url_for('admin_dashboard' if user.is_admin else 'dashboard'))
        
        flash('Invalid email or password. Please try again.', 'danger')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        new_password = request.form.get('new_password', '')
        user = User.query.filter_by(email=email).first()
        
        if user and new_password:
            ticket = PasswordResetTicket(
                user_id=user.id,
                new_password_hash=generate_password_hash(new_password, method='scrypt')
            )
            db.session.add(ticket)
            db.session.commit()
            flash('Password reset request sent to Admin for approval.', 'info')
            return redirect(url_for('login'))
        else:
            flash('Email address not found.', 'danger')
    return render_template('forgot_password.html')

@app.route('/dashboard')
@login_required
def dashboard():
    plans = InvestmentPlan.query.all()
    user_plans = UserPlan.query.filter_by(user_id=current_user.id, is_active=True).all()
    active_plan_ids = [up.plan_id for up in user_plans]
    transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.created_at.desc()).all()
    return render_template('dashboard.html', plans=plans, active_plan_ids=active_plan_ids, transactions=transactions)

@app.route('/claim_daily_bonus', methods=['POST'])
@login_required
def claim_daily_bonus():
    now = datetime.now(timezone.utc)
    bonus_amount = 200.0

    if getattr(current_user, 'last_daily_claim', None):
        last_claim = current_user.last_daily_claim.replace(tzinfo=timezone.utc) if current_user.last_daily_claim.tzinfo is None else current_user.last_daily_claim
        
        if now < last_claim + timedelta(hours=24):
            time_remaining = (last_claim + timedelta(hours=24)) - now
            hours, remainder = divmod(int(time_remaining.total_seconds()), 3600)
            minutes, _ = divmod(remainder, 60)
            flash(f'Already claimed today! Next claim available in {hours}h {minutes}m.', 'warning')
            return redirect(url_for('dashboard'))

    current_user.wallet_balance += bonus_amount
    current_user.last_daily_claim = now

    tx = Transaction(
        user_id=current_user.id,
        tx_type='daily_bonus',
        amount=bonus_amount,
        status='success',
        reference=f"BONUS-{uuid.uuid4().hex[:10]}"
    )
    db.session.add(tx)
    db.session.commit()

    flash('🎉 Daily check-in successful! ₦200 added to your account balance.', 'success')
    return redirect(url_for('dashboard'))

@app.route('/my_products')
@login_required
def my_products():
    user_plans = UserPlan.query.filter_by(user_id=current_user.id).order_by(UserPlan.id.desc()).all()
    user_products = []
    for up in user_plans:
        plan = InvestmentPlan.query.get(up.plan_id)
        if plan:
            user_products.append({
                'plan': plan,
                'days_completed': up.days_completed,
                'is_active': up.is_active,
                'date_purchased': up.last_payout
            })
    return render_template('my_products.html', user_products=user_products)

# --- 5. PROFILE, DEPOSIT, WITHDRAWAL & HISTORY ROUTES ---

@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html', user=current_user)

@app.route('/withdrawals')
@login_required
def withdrawal_history():
    withdrawals = Transaction.query.filter_by(
        user_id=current_user.id, 
        tx_type='withdrawal'
    ).order_by(Transaction.created_at.desc()).all()
    return render_template('withdrawals.html', user=current_user, withdrawals=withdrawals)

@app.route('/transactions')
@login_required
def transaction_history():
    transactions = Transaction.query.filter_by(
        user_id=current_user.id
    ).order_by(Transaction.created_at.desc()).all()
    return render_template('transactions.html', user=current_user, transactions=transactions)

@app.route('/deposit', methods=['GET'])
@login_required
def deposit_page():
    plans = InvestmentPlan.query.order_by(InvestmentPlan.price.asc()).all()
    min_deposit = plans[0].price if plans else 3000
    return render_template('deposit.html', plans=plans, min_deposit=min_deposit)

@app.route('/verify-bank', methods=['GET'])
@login_required
def verify_bank():
    account_number = request.args.get('account_number')
    bank_code = request.args.get('bank_code')

    if not account_number or not bank_code:
        return jsonify({'status': False, 'message': 'Missing details'}), 400

    secret_key = app.config.get('PAYSTACK_SECRET_KEY')
    headers = {
        'Authorization': f'Bearer {secret_key}',
        'Content-Type': 'application/json'
    }

    url = f'https://api.paystack.co/bank/resolve?account_number={account_number}&bank_code={bank_code}'

    try:
        response = requests.get(url, headers=headers)
        res_data = response.json()
        if res_data.get('status'):
            return jsonify({
                'status': True,
                'account_name': res_data['data']['account_name']
            })
        else:
            return jsonify({'status': False, 'message': res_data.get('message', 'Invalid details')})
    except Exception as e:
        return jsonify({'status': False, 'message': str(e)}), 500

@app.route('/withdraw', methods=['GET', 'POST'])
@login_required
def withdraw():
    if request.method == 'GET':
        return render_template('withdraw.html')

    requested_amount = float(request.form.get('amount', 0))
    account_number = request.form.get('account_number')
    bank_code = request.form.get('bank_code')
    account_name = request.form.get('account_name')

    if not current_user.has_purchased_plan:
        flash('Withdrawal locked! You must purchase at least one investment plan before withdrawing.', 'warning')
        return redirect(url_for('withdraw'))

    if requested_amount < 600:
        flash('Minimum withdrawal amount is ₦600.', 'danger')
        return redirect(url_for('withdraw'))

    if current_user.wallet_balance < requested_amount:
        flash('Insufficient funds in wallet.', 'danger')
        return redirect(url_for('withdraw'))

    tariff_rate = 0.15
    net_payout_amount = requested_amount * (1.0 - tariff_rate)

    current_user.account_number = account_number
    current_user.bank_code = bank_code
    current_user.bank_name = BANK_NAMES.get(bank_code, bank_code)  # Resolves real name
    current_user.account_name = account_name

    current_user.wallet_balance -= requested_amount

    ref = f"WD-{uuid.uuid4().hex[:10]}"
    tx = Transaction(
        user_id=current_user.id, 
        tx_type='withdrawal', 
        amount=net_payout_amount, 
        status='pending', 
        reference=ref
    )
    
    db.session.add(tx)
    db.session.commit()
    flash(f'Withdrawal requested for ₦{requested_amount:,.2f}! Net payout after 15% fee: ₦{net_payout_amount:,.2f}.', 'success')
    return redirect(url_for('profile'))

@app.route('/share')
@login_required
def share():
    ref_code = getattr(current_user, 'referral_code', current_user.phone)
    referral_url = url_for('register', ref=ref_code, _external=True)

    referred_users = User.query.filter(
        (User.referred_by == ref_code) | (User.referred_by == current_user.phone)
    ).all()

    processed_referrals = []
    for ref in referred_users:
        has_deposited = Transaction.query.filter_by(
            user_id=ref.id, 
            tx_type='deposit', 
            status='success'
        ).first() is not None
        
        has_purchased_plan = getattr(ref, 'has_purchased_plan', False) or (
            UserPlan.query.filter_by(user_id=ref.id).first() is not None
        )

        commission_earned = getattr(ref, 'has_paid_referral_bonus', False)

        processed_referrals.append({
            'full_name': ref.full_name,
            'email': ref.email,
            'phone': ref.phone,
            'created_at': ref.created_at,
            'has_deposited': has_deposited,
            'has_purchased_plan': has_purchased_plan,
            'commission_earned': commission_earned
        })

    return render_template(
        'share.html', 
        referral_url=referral_url, 
        ref_code=ref_code, 
        referred_users=processed_referrals
    )

@app.route('/deposit/initiate', methods=['POST'])
@login_required
def deposit_initiate():
    amount = float(request.form.get('amount', 0))
    lowest_plan = InvestmentPlan.query.order_by(InvestmentPlan.price.asc()).first()
    min_deposit = lowest_plan.price if lowest_plan else 3000

    if amount < min_deposit:
        flash(f'Minimum deposit amount is ₦{min_deposit:,.2f}.', 'danger')
        return redirect(url_for('deposit_page'))

    ref = f"DEP-{uuid.uuid4().hex[:10]}"
    tx = Transaction(user_id=current_user.id, tx_type='deposit', amount=amount, status='pending', reference=ref)
    db.session.add(tx)
    db.session.commit()

    res = PaystackService.initialize_transaction(current_user.email, amount, ref)
    if res.get('status'):
        return redirect(res['data']['authorization_url'])
    
    flash('Unable to initialize Paystack transaction.', 'danger')
    return redirect(url_for('deposit_page'))

@app.route('/purchase_plan/<int:plan_id>', methods=['POST'])
@login_required
def purchase_plan(plan_id):
    plan = InvestmentPlan.query.get_or_404(plan_id)
    if current_user.wallet_balance < plan.price:
        flash(f'Insufficient wallet balance. Please fund your wallet with at least ₦{plan.price:,.2f}.', 'danger')
        return redirect(url_for('dashboard'))

    current_user.wallet_balance -= plan.price
    current_user.has_purchased_plan = True
    
    user_plan = UserPlan(user_id=current_user.id, plan_id=plan.id)
    db.session.add(user_plan)

    # --- REFERRAL COMMISSION LOGIC ON PLAN PURCHASE ---
    if current_user.referred_by and not getattr(current_user, 'has_paid_referral_bonus', False):
        referrer = User.query.filter_by(referral_code=current_user.referred_by).first()
        if not referrer:
            referrer = User.query.filter_by(phone=current_user.referred_by).first()

        if referrer:
            commission = plan.price * 0.25  # 25% Commission
            referrer.wallet_balance += commission
            current_user.has_paid_referral_bonus = True

            tx_ref = Transaction(
                user_id=referrer.id,
                tx_type='referral',
                amount=commission,
                status='success',
                reference=f"REF-{uuid.uuid4().hex[:10]}"
            )
            db.session.add(tx_ref)

    db.session.commit()
    flash(f'Successfully subscribed to {plan.name}! Daily yields will drop every 24 hours.', 'success')
    return redirect(url_for('dashboard'))

# --- 6. PAYSTACK WEBHOOK ---
@app.route('/api/paystack/webhook', methods=['POST'])
def paystack_webhook():
    signature = request.headers.get('x-paystack-signature')
    if not PaystackService.verify_webhook(request.get_data(), signature):
        return jsonify({'status': 'invalid signature'}), 400

    event = request.json
    if event.get('event') == 'charge.success':
        data = event['data']
        ref = data['reference']
        amount = data['amount'] / 100

        tx = Transaction.query.filter_by(reference=ref, status='pending').first()
        if tx:
            tx.status = 'success'
            user = User.query.get(tx.user_id)
            user.wallet_balance += amount
            db.session.commit()

    return jsonify({'status': 'success'}), 200

# --- 7. ADMIN CONTROL PANEL ---
@app.route('/admin')
@login_required
def admin_dashboard():
    if not current_user.is_admin:
        flash('Access denied. Admin rights required.', 'danger')
        return redirect(url_for('dashboard'))

    users = User.query.order_by(User.created_at.desc()).all()
    plans = InvestmentPlan.query.all()
    pending_withdrawals = Transaction.query.filter_by(tx_type='withdrawal', status='pending').all()
    reset_tickets = PasswordResetTicket.query.filter_by(status='pending').all()
    
    total_users = len(users)
    total_payouts = db.session.query(db.func.sum(Transaction.amount)).filter_by(tx_type='withdrawal', status='success').scalar() or 0.0
    total_deposits = db.session.query(db.func.sum(Transaction.amount)).filter_by(tx_type='deposit', status='success').scalar() or 0.0
    
    # All transactions for unified Activity Log Table
    all_transactions = Transaction.query.order_by(Transaction.created_at.desc()).all()

    return render_template(
        'admin.html', 
        users=users, 
        plans=plans,
        pending_withdrawals=pending_withdrawals, 
        reset_tickets=reset_tickets,
        total_users=total_users,
        total_payouts=total_payouts,
        total_deposits=total_deposits,
        all_transactions=all_transactions,
        banks_map=BANK_NAMES
    )

@app.route('/admin/toggle_block_user/<int:user_id>', methods=['POST'])
@login_required
def admin_toggle_block_user(user_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    
    user = User.query.get_or_404(user_id)
    if user.is_admin:
        flash("You cannot block an admin account!", "danger")
        return redirect(url_for('admin_dashboard'))

    user.is_blocked = not getattr(user, 'is_blocked', False)
    db.session.commit()
    status_msg = "blocked" if user.is_blocked else "unblocked"
    flash(f"User {user.full_name} has been {status_msg}.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/approve_withdrawal/<int:tx_id>', methods=['POST'])
@login_required
def admin_approve_withdrawal(tx_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))

    tx = Transaction.query.get_or_404(tx_id)
    if tx.status != 'pending':
        flash('This withdrawal request has already been processed.', 'warning')
        return redirect(url_for('admin_dashboard'))

    user = User.query.get(tx.user_id)
    tx.status = 'success'
    db.session.commit()
    
    flash(f"Withdrawal request of ₦{tx.amount:,.2f} for {user.full_name} approved manually!", 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/reject_withdrawal/<int:tx_id>', methods=['POST'])
@login_required
def admin_reject_withdrawal(tx_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))

    tx = Transaction.query.get_or_404(tx_id)
    if tx.status != 'pending':
        flash('This withdrawal request has already been processed.', 'warning')
        return redirect(url_for('admin_dashboard'))

    user = User.query.get(tx.user_id)
    if user:
        user.wallet_balance += tx.amount

    tx.status = 'failed'
    db.session.commit()
    flash(f"Withdrawal of ₦{tx.amount:,.2f} rejected and refunded to {user.full_name}'s wallet.", "info")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/update_wallet/<int:user_id>', methods=['POST'])
@login_required
def admin_update_wallet(user_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
        
    user = User.query.get_or_404(user_id)
    new_balance = float(request.form.get('wallet_balance', 0))
    user.wallet_balance = new_balance
    db.session.commit()
    flash(f"Updated {user.full_name}'s wallet balance to ₦{new_balance:,.2f}.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/manual_deposit/<int:user_id>', methods=['POST'])
@login_required
def admin_manual_deposit(user_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    user = User.query.get_or_404(user_id)
    amount = float(request.form.get('amount', 0))
    if amount > 0:
        user.wallet_balance += amount
        tx = Transaction(
            user_id=user.id,
            tx_type='deposit',
            amount=amount,
            status='success',
            reference=f"MAN-{uuid.uuid4().hex[:10]}"
        )
        db.session.add(tx)
        db.session.commit()
        flash(f"Credited ₦{amount:,.2f} to {user.full_name}'s wallet.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/activate_plan/<int:user_id>', methods=['POST'])
@login_required
def admin_activate_plan(user_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    user = User.query.get_or_404(user_id)
    plan_id = int(request.form.get('plan_id', 0))
    plan = InvestmentPlan.query.get(plan_id)
    if plan:
        user.has_purchased_plan = True
        user_plan = UserPlan(user_id=user.id, plan_id=plan.id)
        db.session.add(user_plan)
        db.session.commit()
        flash(f"Activated {plan.name} for {user.full_name}.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/approve_password/<int:ticket_id>', methods=['POST'])
@login_required
def admin_approve_password(ticket_id):
    if not current_user.is_admin:
        return redirect(url_for('dashboard'))
    ticket = PasswordResetTicket.query.get_or_404(ticket_id)
    user = User.query.get(ticket.user_id)
    if user:
        user.password_hash = ticket.new_password_hash
        ticket.status = 'approved'
        db.session.commit()
        flash(f"Password reset approved for {user.full_name}.", "success")
    return redirect(url_for('admin_dashboard'))

# --- 8. LOCAL APPLICATION ENTRYPOINT ---
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
