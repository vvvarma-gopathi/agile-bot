from fastapi import HTTPException,status
from app.auth.models import Users,Roles
from app.auth.schemas import UserCreate,UserLogin,MessageResponse,ProfileResponse,SelectUser
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from pwdlib.hashers.bcrypt import BcryptHasher
from app.auth.dependencies import create_access_token
from sqlalchemy import select
from app.auth.tokens import issue_refresh_token,purge_expired,set_refresh_cookie
from app.core.config import settings



#password hashing algorithm with argon2
hasher_algorithm=Argon2Hasher(
    time_cost=2,
    memory_cost=2048,
    parallelism=3
)

#bcrypt password hashing algorithm defining
bcrypt_hasher=BcryptHasher()

password_hasher =PasswordHash((hasher_algorithm, bcrypt_hasher))

def hash_password(password:str)->str:
    return password_hasher.hash(password)

def verify_password(password:str,hash_password:str)->bool:
    return password_hasher.verify(password,hash_password)

def helper_function(user:dict):
    user_details = Users(**user)
    return user_details


def create_user(user:UserCreate,db):
    user_result = db.scalar(select(Users).where(Users.email==user.email))
    user_by_user_name=db.scalar(select(Users).where(Users.user_name==user.user_name))
    user_by_number=db.scalar(select(Users).where(Users.phone_number==user.phone_number))
    if user_result:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,detail="An account with this email already exists")
    if user_by_user_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,detail="This username is already taken")
    if user_by_number:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,detail="An account with this phone number already exists")
    else:
        user_details = user.model_dump()
        user_details['hashed_password'] = hash_password(user_details['hashed_password'])
        user_details['role_id']=int(user_details['role_id'])
        user_instance = helper_function(user_details)
        db.add(user_instance)
        db.commit()
        db.refresh(user_instance)
        return MessageResponse(message="user registered successfully..")

def authenticate_user(user:UserLogin,db,response=None,user_agent=None):
    user_result = db.scalar(select(Users).where(Users.email==user.email))
    if user_result and verify_password(user.hashed_password,user_result.hashed_password):
        if not user_result.is_active or user_result.is_deleted:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,detail='This account is not active')
        jwt_token=create_access_token({'id':user_result.id,'user_name':user_result.user_name,'role_id':user_result.role_id})
        raw_refresh,_=issue_refresh_token(db,user_result.id,user_agent=user_agent)   # new session family
        purge_expired(db)
        db.commit()
        if response is not None:
            set_refresh_cookie(response,raw_refresh)
        return {'access_token':jwt_token,'token_type':'bearer','expires_in':settings.ACCESS_TOKEN_MINUTES*60}
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,detail='Invalid User Credentials')

def profile(payload:dict,db):
    user_result=db.scalar(select(Users).where(Users.id==payload['id']))
    return user_result

async def profile_dash(payload,db):
    user=db.scalar(select(Users).where(Users.id==payload['id']))
    role=db.scalar(select(Roles).where(Roles.id==user.role_id))
    return ProfileResponse(user_name=user.user_name,role=role.name,user_id=user.id)

async def get_users(payload,db):
    users=db.scalars(select(Users)).all()
    if not users:
        return MessageResponse(message='no users found')
    results=[]
    for record in users:
        results.append(SelectUser(user_name=record.user_name,id=record.id))
    return results