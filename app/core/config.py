import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    DATABASE_URL:str=os.getenv("DATABASE_URL") or os.getenv("Database_URL")
    JWT_SecretKey:str=os.getenv("JWT_SecretKey")
    JWT_Hashing_Algorithm:str=os.getenv("JWT_Hashing_Algorithm")
    REDIS_URL=os.getenv("Redis_url")
    REDIS_PORT=int(os.getenv("Redis_port") or "6379")
    GeminiModel='gemini-3.5-flash-lite'
    GeminiApiKey=os.getenv('GeminiApiKey')
    Broker=os.getenv('Broker')
    Backend=os.getenv('Backend')
    # --- token lifetimes / cookie policy ---
    ACCESS_TOKEN_MINUTES:int=int(os.getenv('ACCESS_TOKEN_MINUTES') or '60')
    REFRESH_TOKEN_DAYS:int=int(os.getenv('REFRESH_TOKEN_DAYS') or '7')
    REFRESH_REUSE_GRACE_SECONDS:int=int(os.getenv('REFRESH_REUSE_GRACE_SECONDS') or '10')
    COOKIE_SECURE:bool=(os.getenv('COOKIE_SECURE') or 'false').lower()=='true'   # set true behind https
    COOKIE_SAMESITE:str=os.getenv('COOKIE_SAMESITE') or 'lax'

settings=Settings()