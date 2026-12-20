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

settings=Settings()