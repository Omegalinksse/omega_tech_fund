import requests
import hmac
import hashlib
from flask import current_app

class PaystackService:
    BASE_URL = "https://api.paystack.co"

    @classmethod
    def get_headers(cls):
        secret_key = current_app.config.get('PAYSTACK_SECRET_KEY', '')
        return {
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json"
        }

    @classmethod
    def initialize_transaction(cls, email, amount_ngn, reference):
        url = f"{cls.BASE_URL}/transaction/initialize"
        payload = {
            "email": email,
            "amount": int(amount_ngn * 100),  # Paystack processes amounts in Kobo
            "reference": reference,
            "callback_url": f"{current_app.config.get('PREFERRED_URL_SCHEME', 'http')}://{current_app.config.get('SERVER_NAME', '127.0.0.1:5000')}/dashboard"
        }
        try:
            res = requests.post(url, json=payload, headers=cls.get_headers(), timeout=10)
            return res.json()
        except Exception as e:
            return {"status": False, "message": str(e)}

    @classmethod
    def create_transfer_recipient(cls, name, account_number, bank_code):
        url = f"{cls.BASE_URL}/transferrecipient"
        payload = {
            "type": "nuban",
            "name": name,
            "account_number": account_number,
            "bank_code": bank_code,
            "currency": "NGN"
        }
        try:
            res = requests.post(url, json=payload, headers=cls.get_headers(), timeout=10)
            data = res.json()
            if data.get('status'):
                return data['data']['recipient_code']
            return None
        except Exception:
            return None

    @classmethod
    def initiate_transfer(cls, amount_ngn, recipient_code, reason="Omega Tech Fund Payout"):
        url = f"{cls.BASE_URL}/transfer"
        payload = {
            "source": "balance",
            "amount": int(amount_ngn * 100),
            "recipient": recipient_code,
            "reason": reason
        }
        try:
            res = requests.post(url, json=payload, headers=cls.get_headers(), timeout=10)
            return res.json()
        except Exception as e:
            return {"status": False, "message": str(e)}

    @staticmethod
    def verify_webhook(request_body, signature):
        if not signature:
            return False
        try:
            secret = current_app.config.get('PAYSTACK_SECRET_KEY', '').encode('utf-8')
            computed_hmac = hmac.new(secret, request_body, hashlib.sha512).hexdigest()
            return hmac.compare_digest(computed_hmac, signature)
        except Exception:
            return False
