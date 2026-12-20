from fastapi import Depends,status,APIRouter,Request,Response,HTTPException
from fastapi.responses import JSONResponse
from app.auth.schemas import UserCreate,UserResponse,UserLogin,TokenResponse,MessageResponse,ProfileResponse,SelectUser
from app.auth.services import create_user,authenticate_user,profile,profile_dash,get_users
from app.core.database import get_db
from app.auth.dependencies import user_form, user_login_form, validate_project_manager_admin, validate_user, create_access_token
from app.auth.tokens import REFRESH_COOKIE, clear_refresh_cookie, revoke_by_raw, rotate_refresh_token, set_refresh_cookie
from app.core.config import settings
from typing import Annotated


auth_router = APIRouter(prefix="/auth",tags=["AUTHENTICATION"])

@auth_router.post("/register",response_model=MessageResponse,status_code=status.HTTP_201_CREATED)
def register_user(user:Annotated[UserCreate,Depends(user_form)],db=Depends(get_db)):
    return create_user(user=user,db=db)

@auth_router.post("/login",response_model=TokenResponse,status_code=status.HTTP_200_OK)
def login_user(user:Annotated[UserLogin,Depends(user_login_form)],request:Request,response:Response,db=Depends(get_db)):
    return authenticate_user(user=user,db=db,response=response,user_agent=request.headers.get('user-agent'))

#exchange the refresh cookie for a NEW access token AND a NEW refresh token (rotation)
@auth_router.post("/refresh",response_model=TokenResponse,status_code=status.HTTP_200_OK)
def refresh_session(request:Request,response:Response,db=Depends(get_db)):
    raw=request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,detail='No active session. Please log in.')
    try:
        user,new_raw=rotate_refresh_token(db,raw,request.headers.get('user-agent'))
    except HTTPException as exc:
        # headers set on the injected `response` are dropped when raising, so build the 401 ourselves
        failed=JSONResponse(status_code=exc.status_code,content={'detail':exc.detail})
        clear_refresh_cookie(failed)
        return failed
    if new_raw:
        set_refresh_cookie(response,new_raw)
    token=create_access_token({'id':user.id,'user_name':user.user_name,'role_id':user.role_id})   # role re-read from the database
    return {'access_token':token,'token_type':'bearer','expires_in':settings.ACCESS_TOKEN_MINUTES*60}

@auth_router.post("/logout",response_model=MessageResponse,status_code=status.HTTP_200_OK)
def logout(request:Request,response:Response,db=Depends(get_db)):
    revoke_by_raw(db,request.cookies.get(REFRESH_COOKIE))
    clear_refresh_cookie(response)
    return MessageResponse(message='logged out')

@auth_router.get("/profile",response_model=UserResponse,status_code=status.HTTP_200_OK)
def get_profile(payload:dict=Depends(validate_user),db=Depends(get_db)):
    return profile(payload,db)

@auth_router.get("/profile/dash",response_model=ProfileResponse,status_code=status.HTTP_200_OK)
async def get_profile_dash(payload:dict=Depends(validate_user),db=Depends(get_db)):
    return await profile_dash(payload,db)

@auth_router.get('/select/users',response_model=list[SelectUser],status_code=status.HTTP_200_OK)
async def display_users(payload=Depends(validate_project_manager_admin),db=Depends(get_db)):
    return await get_users(payload,db)