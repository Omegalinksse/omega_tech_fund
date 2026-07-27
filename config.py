import os
from dotenv import load_dotenv

# Load environment variables from .env file if present
load_dotenv()

class Config:
    # Security & Database Configuration
    SECRET_KEY = os.getenv('SECRET_KEY', 'default-fallback-key-2026')
    
    # Fix for Render: Render provides PostgreSQL URLs starting with "postgres://", 
    # but SQLAlchemy requires "postgresql://"
    database_url = os.getenv('DATABASE_URL', 'sqlite:///omega_tech.db')
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
        
    SQLALCHEMY_DATABASE_URI = database_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Paystack Configuration (Loaded from Environment Variables for Security)
    PAYSTACK_PUBLIC_KEY = os.getenv('PAYSTACK_PUBLIC_KEY', 'pk_live_placeholder')
    PAYSTACK_SECRET_KEY = os.getenv('PAYSTACK_SECRET_KEY', 'sk_live_placeholder')
    
    # Social / Community Links
    TELEGRAM_GROUP = os.getenv('TELEGRAM_GROUP', '#')
    TELEGRAM_CHANNEL = os.getenv('TELEGRAM_CHANNEL', '#')
    WHATSAPP_GROUP = os.getenv('WHATSAPP_GROUP', '#')
