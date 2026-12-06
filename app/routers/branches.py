from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List
from app.core.database import get_db
from app.models.branch import Branch
from app.schemas.branch import BranchCreate, BranchUpdate, BranchResponse
from app.routers.auth import get_current_user, require_permission
from app.models.user import User, UserRole
from app.services.backup_restore_service import protect_or_archive_delete
from app.services.telegram_security_service import send_security_alert

router = APIRouter(prefix="/branches", tags=["Branches"])

@router.get("", response_model=List[BranchResponse])
@router.get("/", response_model=List[BranchResponse])
def get_branches(
    active_only: bool = Query(False, description="Filter only active branches"),
    db: Session = Depends(get_db)
):
    """List all store branches with optional active filter."""
    query = db.query(Branch)
    if active_only:
        query = query.filter(Branch.is_active == True)
    return query.order_by(Branch.name.asc()).all()

@router.get("/{branch_id}", response_model=BranchResponse)
def get_branch_by_id(branch_id: int, db: Session = Depends(get_db)):
    """Retrieve store branch details by ID."""
    branch = db.query(Branch).filter(Branch.id == branch_id).first()
    if not branch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    return branch

@router.post("", response_model=BranchResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=BranchResponse, status_code=status.HTTP_201_CREATED)
def create_branch(
    branch_in: BranchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("branches"))
):
    """🔒 Protected endpoint: Create a new branch (Admin or permitted Staff)."""
    
    existing = db.query(Branch).filter(
        (Branch.name == branch_in.name) | (Branch.code == branch_in.code)
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Branch name or code already exists")
    
    branch = Branch(**branch_in.dict())
    db.add(branch)
    db.commit()
    db.refresh(branch)
    return branch

@router.put("/{branch_id}", response_model=BranchResponse)
def update_branch(
    branch_id: int,
    branch_in: BranchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("branches"))
):
    """🔒 Protected endpoint: Update store branch details (Admin or permitted Staff)."""
    
    branch = db.query(Branch).filter(Branch.id == branch_id).first()
    if not branch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    
    update_data = branch_in.dict(exclude_unset=True)
    if "name" in update_data or "code" in update_data:
        new_name = update_data.get("name", branch.name)
        new_code = update_data.get("code", branch.code)
        clash = (
            db.query(Branch)
            .filter(
                Branch.id != branch_id,
                (Branch.name == new_name) | (Branch.code == new_code),
            )
            .first()
        )
        if clash:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Branch name or code already exists",
            )
    for field, value in update_data.items():
        setattr(branch, field, value)
    
    db.commit()
    db.refresh(branch)
    return branch

@router.delete("/{branch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_branch(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """🔒 Protected endpoint: Delete store branch (Admin only)."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin permission required")
    
    branch = db.query(Branch).filter(Branch.id == branch_id).first()
    if not branch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    
    branch_name = branch.name
    auto_reloaded = protect_or_archive_delete(db, "branch", branch, current_user.email)
    if auto_reloaded:
        return None

    db.delete(branch)
    db.commit()
    send_security_alert(
        "🗑️ Branch Deleted",
        {"Branch": f"#{branch_id} {branch_name}", "Deleted By": current_user.email},
    )
    return None
