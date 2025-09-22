"""Server-rendered dashboard built with Jinja2 templates and HTMX."""

from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from ledgerly.api.accounts import balance_of
from ledgerly.api.auth import authenticate
from ledgerly.api.transactions import filtered
from ledgerly.config import get_settings
from ledgerly.deps import SessionDep, user_from_token
from ledgerly.models import Account, Category, RecurringPayment, Transaction, User
from ledgerly.security import create_token
from ledgerly.services import nl_query, reports
from ledgerly.services.budgets import budget_status

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def money(value: Any) -> str:
    return f"{value:,.2f}"


templates.env.filters["money"] = money


async def web_user(request: Request, session: SessionDep) -> User | None:
    try:
        return await user_from_token(session, request.cookies.get("access_token"))
    except HTTPException:
        return None


def to_login() -> RedirectResponse:
    return RedirectResponse("/login", status_code=303)


@router.get("/", response_class=HTMLResponse)
async def home(request: Request, session: SessionDep) -> Response:
    return RedirectResponse("/dashboard" if await web_user(request, session) else "/login", 303)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> Response:
    return templates.TemplateResponse(request, "login.html", {"error": None})


@router.post("/login", response_class=HTMLResponse)
async def login_submit(
    request: Request,
    session: SessionDep,
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
) -> Response:
    user = await authenticate(session, email, password)
    if user is None:
        return templates.TemplateResponse(
            request, "login.html", {"error": "Wrong email or password"}, status_code=401
        )
    response = RedirectResponse("/dashboard", status_code=303)
    response.set_cookie(
        "access_token",
        create_token(str(user.id)),
        httponly=True,
        samesite="lax",
        secure=get_settings().environment == "production",
        max_age=get_settings().access_token_minutes * 60,
    )
    return response


@router.post("/logout")
async def logout() -> Response:
    response = to_login()
    response.delete_cookie("access_token")
    return response


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, session: SessionDep) -> Response:
    user = await web_user(request, session)
    if user is None:
        return to_login()
    today = date.today()
    accounts = list(
        await session.scalars(select(Account).where(Account.user_id == user.id, Account.archived.is_(False)))
    )
    balances = [(a, await balance_of(session, a)) for a in accounts]
    context = {
        "user": user,
        "summary": await reports.monthly_summary(session, user.id, today),
        "balances": balances,
        "budgets": await budget_status(session, user.id, today),
        "cashflow": await reports.cashflow(session, user.id, today, 6),
        "upcoming": list(
            await session.scalars(
                select(RecurringPayment)
                .where(
                    RecurringPayment.user_id == user.id,
                    RecurringPayment.active.is_(True),
                    RecurringPayment.next_due <= today + timedelta(days=14),
                )
                .order_by(RecurringPayment.next_due)
            )
        ),
        "unusual": list(
            await session.scalars(
                select(Transaction)
                .where(Transaction.user_id == user.id, Transaction.is_anomaly.is_(True))
                .order_by(Transaction.date.desc())
                .limit(5)
            )
        ),
    }
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.get("/transactions", response_class=HTMLResponse)
async def transactions_page(request: Request, session: SessionDep, q: str = "") -> Response:
    user = await web_user(request, session)
    if user is None:
        return to_login()
    query = filtered(user.id, None, None, None, None, q or None, None, None, False, False)
    rows = list(await session.scalars(query.order_by(Transaction.date.desc()).limit(100)))
    names = {c.id: c.name for c in await session.scalars(select(Category).where(Category.user_id == user.id))}
    context = {"user": user, "rows": rows, "names": names, "q": q}
    # HTMX search requests only need the table body.
    template = "_tx_rows.html" if request.headers.get("HX-Request") else "transactions.html"
    return templates.TemplateResponse(request, template, context)


@router.post("/ask", response_class=HTMLResponse)
async def ask(request: Request, session: SessionDep, question: Annotated[str, Form()]) -> Response:
    user = await web_user(request, session)
    if user is None:
        return HTMLResponse("Please sign in again.", status_code=401)
    result = await nl_query.answer(session, user.id, question[:500])
    return templates.TemplateResponse(request, "_answer.html", {"result": result})
