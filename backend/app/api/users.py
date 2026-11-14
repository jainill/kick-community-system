from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.database.dependencies import get_db
from backend.app.schemas.user import UserRegistration
from backend.app.services.user_service import register_user

router = APIRouter(
    prefix="/users",
    tags=["Users"]
)


@router.post("/register")
def create_user(
    registration: UserRegistration,
    db: Session = Depends(get_db)
):
    result = register_user(db, registration)

    if not result["success"]:
        raise HTTPException(
            status_code=409,
            detail=result["message"]
        )

    return result