from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ledgerly.deps import CurrentUser, SessionDep, get_owned
from ledgerly.models import Category, CategoryRule
from ledgerly.schemas.finance import CategoryCreate, CategoryOut, CategoryUpdate, RuleCreate, RuleOut

router = APIRouter(tags=["categories"])


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(user: CurrentUser, session: SessionDep) -> list[Category]:
    rows = await session.scalars(
        select(Category).where(Category.user_id == user.id).order_by(Category.kind, Category.name)
    )
    return list(rows)


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(data: CategoryCreate, user: CurrentUser, session: SessionDep) -> Category:
    if data.parent_id is not None:
        await get_owned(session, Category, data.parent_id, user)
    category = Category(user_id=user.id, **data.model_dump())
    session.add(category)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a category with this name") from exc
    return category


@router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: int, data: CategoryUpdate, user: CurrentUser, session: SessionDep
) -> Category:
    category = await get_owned(session, Category, category_id, user)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(category, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a category with this name") from exc
    return category


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(category_id: int, user: CurrentUser, session: SessionDep) -> Response:
    category = await get_owned(session, Category, category_id, user)
    await session.delete(category)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/rules", response_model=list[RuleOut])
async def list_rules(user: CurrentUser, session: SessionDep) -> list[CategoryRule]:
    rows = await session.scalars(
        select(CategoryRule)
        .where(CategoryRule.user_id == user.id, CategoryRule.priority >= 0)
        .order_by(CategoryRule.priority.desc(), CategoryRule.pattern)
    )
    return list(rows)


@router.post("/rules", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
async def create_rule(data: RuleCreate, user: CurrentUser, session: SessionDep) -> CategoryRule:
    await get_owned(session, Category, data.category_id, user)
    rule = CategoryRule(user_id=user.id, **data.model_dump())
    session.add(rule)
    await session.commit()
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(rule_id: int, user: CurrentUser, session: SessionDep) -> Response:
    rule = await get_owned(session, CategoryRule, rule_id, user)
    await session.delete(rule)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
