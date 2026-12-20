import json
from datetime import timedelta

async def redis_get(key,request)->str:
    data = await request.app.state.redis.get(key)
    if not data:
        return None
    return data

async def redis_set(key,value,request):
    """this is the function to set a value in redis database"""
    await request.app.state.redis.set(key,str(value),ex=timedelta(hours=6))
    return True
