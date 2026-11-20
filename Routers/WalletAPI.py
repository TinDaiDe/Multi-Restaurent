"""Wallet Top-Up / Withdraw & Sandbox Payment Token APIs."""
from datetime import datetime, timezone
import hashlib
import hmac
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.model.database import get_db
from app.model.entities import User, UserRole, Wallet, WalletOwner, WalletTransaction, WalletTxType, utcnow
from app.schemas.customer import Payload
from app.schemas.operations import PositiveMoney
from app.services import audit, auth, finance
from app.services.customer import number

router = APIRouter(tags=["Wallet & Payments"])

OWNER_BY_ROLE = {
    UserRole.CUSTOMER: WalletOwner.CUSTOMER,
    UserRole.RESTAURANT_MANAGER: WalletOwner.RESTAURANT,
    UserRole.DRIVER: WalletOwner.DRIVER,
}


class WalletAmountPayload(Payload):
    amount: PositiveMoney
    note: Annotated[str, Field(max_length=200)] | None = None


class SandboxPaymentTokenPayload(Payload):
    payment_method: Literal["WALLET", "VNPAY", "MOMO"]
    amount: PositiveMoney


def _serialize_wallet(db: Session, wallet: Wallet | None, role: UserRole) -> dict:
    if wallet is None:
        return {
            "user_id": None,
            "owner_type": role.value,
            "balance": 0.0,
            "locked_balance": 0.0,
            "available_balance": 0.0,
            "min_required_balance": 0.0,
            "is_locked_for_dispatch": False,
            "currency": "VND",
            "transactions": [],
        }
    tx_rows = list(
        db.scalars(
            select(WalletTransaction)
            .where(WalletTransaction.wallet_id == wallet.id)
            .order_by(WalletTransaction.created_at.desc(), WalletTransaction.id.desc())
            .limit(25)
        )
    )
    return {
        "user_id": wallet.user_id,
        "owner_type": wallet.owner_type.value,
        "balance": number(wallet.balance),
        "locked_balance": number(wallet.locked_balance),
        "available_balance": round(number(wallet.balance) - number(wallet.locked_balance), 2),
        "min_required_balance": number(wallet.min_required_balance),
        "is_locked_for_dispatch": bool(wallet.is_locked_for_dispatch),
        "currency": wallet.currency,
        "transactions": [
            {
                "id": t.id,
                "order_id": t.order_id,
                "tx_type": t.tx_type.value,
                "amount": number(t.amount),
                "balance_before": number(t.balance_before),
                "balance_after": number(t.balance_after),
                "description": t.description,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in tx_rows
        ],
    }


@router.get("/api/v1/wallet/me")
def get_my_wallet(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    owner_type = OWNER_BY_ROLE.get(user.role)
    if owner_type is None:
        return _serialize_wallet(db, None, user.role)
    wallet = finance.wallets_for(db, {user.id: owner_type})[user.id]
    db.commit()
    db.refresh(wallet)
    return _serialize_wallet(db, wallet, user.role)


@router.post("/api/v1/wallet/topup")
def topup_wallet(payload: WalletAmountPayload, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    owner_type = OWNER_BY_ROLE.get(user.role)
    if owner_type is None:
        raise HTTPException(403, "Tài khoản quản trị không dùng ví giao dịch cá nhân.")
    wallet = finance.wallets_for(db, {user.id: owner_type})[user.id]
    before = number(wallet.balance)
    note = (payload.note or "").strip() or f"Nạp tiền vào ví ({owner_type.value})"
    finance.post(db, wallet, None, WalletTxType.TOPUP, payload.amount, note)
    if wallet.owner_type == WalletOwner.DRIVER and (wallet.balance - wallet.locked_balance) >= wallet.min_required_balance:
        wallet.is_locked_for_dispatch = False
    audit.record(
        db,
        user.id,
        "WALLET_TOPUP",
        "wallet",
        wallet.id,
        before={"balance": before},
        after={"balance": number(wallet.balance), "topup": number(payload.amount)},
    )
    db.commit()
    db.refresh(wallet)
    return {"ok": True, "wallet": _serialize_wallet(db, wallet, user.role)}


@router.post("/api/v1/wallet/withdraw")
def withdraw_wallet(payload: WalletAmountPayload, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    owner_type = OWNER_BY_ROLE.get(user.role)
    if owner_type is None:
        raise HTTPException(403, "Tài khoản quản trị không dùng ví giao dịch cá nhân.")
    wallet = finance.wallets_for(db, {user.id: owner_type})[user.id]
    available = wallet.balance - wallet.locked_balance
    if available < payload.amount:
        raise HTTPException(409, "Số dư khả dụng (sau khi trừ tiền giữ chỗ COD) không đủ để rút.")
    before = number(wallet.balance)
    note = (payload.note or "").strip() or f"Rút tiền từ ví ({owner_type.value})"
    finance.post(db, wallet, None, WalletTxType.WITHDRAW, -payload.amount, note)
    audit.record(
        db,
        user.id,
        "WALLET_WITHDRAW",
        "wallet",
        wallet.id,
        before={"balance": before},
        after={"balance": number(wallet.balance), "withdraw": number(payload.amount)},
    )
    db.commit()
    db.refresh(wallet)
    return {"ok": True, "wallet": _serialize_wallet(db, wallet, user.role)}


@router.post("/api/v1/payments/sandbox/token")
def issue_sandbox_payment_token(
    payload: SandboxPaymentTokenPayload,
    user: User = Depends(auth.current_customer),
    db: Session = Depends(get_db),
):
    if payload.payment_method == "WALLET":
        wallet = finance.wallets_for(db, {user.id: WalletOwner.CUSTOMER})[user.id]
        db.commit()
        if wallet.balance - wallet.locked_balance < payload.amount:
            raise HTTPException(409, "Số dư ví khách hàng không đủ. Vui lòng nạp thêm hoặc chọn COD.")
    nonce = f"{user.id}:{payload.payment_method}:{int(datetime.now(timezone.utc).timestamp())}:{secrets.token_hex(6)}"
    sig = hmac.new(auth._secret(), nonce.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    token = f"SBX-{payload.payment_method}-{sig}"
    return {
        "payment_method": payload.payment_method,
        "amount": number(payload.amount),
        "payment_token": token,
        "expires_in": 300,
        "sandbox": True,
        "issued_at": utcnow().isoformat(),
    }
