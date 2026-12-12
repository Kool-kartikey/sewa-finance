"""Pure-Python deterministic ledger aggregation and reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sewa_finance.domain.exceptions import CurrencyMismatchError, ValidationError
from sewa_finance.domain.models import (
    BalanceSnapshot,
    BudgetPeriod,
    Obligation,
    ObligationStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
    UserProfile,
)


@dataclass(frozen=True)
class LedgerSummary:
    """Deterministic period ledger state as of a local cutoff timestamp."""

    as_of_date: date
    actual_earned_income_minor: int
    paid_expenses_minor: int
    eligible_refunds_minor: int
    earmarked_savings_minor: int
    pending_income_minor: int
    debt_proceeds_minor: int
    realized_balance_minor: int
    reconciled_cash_minor: int
    reconciliation_mismatch: bool
    remaining_obligations_minor: int
    tomorrow_obligations_minor: int


class Ledger:
    """In-memory deterministic ledger with idempotency and currency/ownership checks."""

    def __init__(self, user: UserProfile, period: BudgetPeriod) -> None:
        if user.uid != period.uid:
            raise ValidationError("UserProfile.uid must match BudgetPeriod.uid.")
        if user.currency != period.currency:
            raise CurrencyMismatchError(
                f"User currency {user.currency} does not match period currency {period.currency}."
            )
        self.user = user
        self.period = period
        self._tz = ZoneInfo(user.timezone)
        self._transactions: dict[str, Transaction] = {}
        self._idempotency_keys: set[str] = set()
        self._obligations: dict[str, Obligation] = {}

    def add_transaction(self, tx: Transaction) -> bool:
        """Add a transaction idempotently. Returns False if deduplicated by idempotency_key."""
        if tx.uid != self.user.uid:
            raise ValidationError("Transaction uid does not match ledger user.")
        if tx.currency != self.period.currency:
            raise CurrencyMismatchError(
                f"Transaction currency {tx.currency} != period currency {self.period.currency}."
            )
        if tx.idempotency_key is not None:
            if tx.idempotency_key in self._idempotency_keys:
                return False
            self._idempotency_keys.add(tx.idempotency_key)
        self._transactions[tx.transaction_id] = tx
        return True

    def replace_transaction(self, tx: Transaction) -> None:
        """Edit or reverse an existing transaction by transaction_id."""
        if tx.uid != self.user.uid:
            raise ValidationError("Transaction uid does not match ledger user.")
        if tx.currency != self.period.currency:
            raise CurrencyMismatchError(
                f"Transaction currency {tx.currency} != period currency {self.period.currency}."
            )
        if tx.transaction_id not in self._transactions:
            raise ValidationError(f"Unknown transaction_id: {tx.transaction_id}")
        self._transactions[tx.transaction_id] = tx

    def add_obligation(self, obligation: Obligation) -> None:
        """Add or update a confirmed obligation."""
        if obligation.uid != self.user.uid:
            raise ValidationError("Obligation uid does not match ledger user.")
        if obligation.currency != self.period.currency:
            raise CurrencyMismatchError(
                f"Obligation currency {obligation.currency} != period currency {self.period.currency}."
            )
        self._obligations[obligation.obligation_id] = obligation

    def summarize(
        self,
        as_of: datetime,
        snapshot: BalanceSnapshot | None = None,
    ) -> LedgerSummary:
        """Compute exact realized balance and obligations up to as_of (leakage-free)."""
        if as_of.tzinfo is None:
            raise ValidationError("as_of must be timezone-aware.")
        as_of_local_date = as_of.astimezone(self._tz).date()

        earned_income = 0
        paid_expenses = 0
        eligible_refunds = 0
        earmarked_from_transfers = 0
        pending_income = 0
        debt_proceeds = 0

        settled_expenses_by_id: dict[str, int] = {}
        settled_refunds: list[Transaction] = []

        for tx in self._transactions.values():
            if tx.recorded_at > as_of:
                continue
            tx_local_date = tx.effective_at.astimezone(self._tz).date()
            if tx_local_date < self.period.period_start or tx_local_date > as_of_local_date:
                continue
            if tx.status == TransactionStatus.REVERSED:
                continue
            if tx.status == TransactionStatus.PENDING:
                if tx.tx_type == TransactionType.INCOME:
                    pending_income += tx.amount_minor
                continue

            # SETTLED events
            if tx.tx_type == TransactionType.INCOME:
                earned_income += tx.amount_minor
            elif tx.tx_type == TransactionType.EXPENSE:
                paid_expenses += tx.amount_minor
                settled_expenses_by_id[tx.transaction_id] = tx.amount_minor
            elif tx.tx_type == TransactionType.REFUND:
                settled_refunds.append(tx)
            elif tx.tx_type == TransactionType.SAVINGS_TRANSFER:
                earmarked_from_transfers += tx.amount_minor
            elif tx.tx_type == TransactionType.DEBT_PROCEED:
                debt_proceeds += tx.amount_minor
            elif tx.tx_type == TransactionType.TRANSFER:
                # Owned-account transfer: neither income nor spending.
                pass

        # Refunds are linked reversals, never earned income: require a valid linked expense
        # and cap cumulative eligible refunds per expense at the original expense amount.
        refunded_per_tx: dict[str, int] = {}
        for ref_tx in sorted(settled_refunds, key=lambda t: (t.recorded_at, t.transaction_id)):
            target_id = ref_tx.linked_ref_id
            if not target_id or target_id not in settled_expenses_by_id:
                continue
            max_refundable = settled_expenses_by_id[target_id]
            already_refunded = refunded_per_tx.get(target_id, 0)
            remaining_cap = max(0, max_refundable - already_refunded)
            applied = min(ref_tx.amount_minor, remaining_cap)
            if applied > 0:
                eligible_refunds += applied
                refunded_per_tx[target_id] = already_refunded + applied

        realized_balance = (
            self.period.opening_allocated_minor
            + earned_income
            + eligible_refunds
            - paid_expenses
        )

        if snapshot is not None:
            if snapshot.uid != self.user.uid:
                raise ValidationError("BalanceSnapshot uid does not match ledger user.")
            if snapshot.currency != self.period.currency:
                raise CurrencyMismatchError(
                    f"Snapshot currency {snapshot.currency} != period currency {self.period.currency}."
                )
            reconciled_cash = snapshot.total_allocated_cash_minor
            earmarked_savings = max(earmarked_from_transfers, snapshot.earmarked_savings_minor)
            mismatch = reconciled_cash != realized_balance
        else:
            reconciled_cash = max(0, realized_balance)
            earmarked_savings = earmarked_from_transfers
            mismatch = False

        tomorrow = as_of_local_date + timedelta(days=1)
        remaining_obligations = 0
        tomorrow_obligations = 0
        for ob in self._obligations.values():
            if ob.status != ObligationStatus.PENDING:
                continue
            if self.period.period_start <= ob.due_date <= self.period.period_end:
                remaining_obligations += ob.amount_minor
            if ob.due_date == tomorrow:
                tomorrow_obligations += ob.amount_minor

        return LedgerSummary(
            as_of_date=as_of_local_date,
            actual_earned_income_minor=earned_income,
            paid_expenses_minor=paid_expenses,
            eligible_refunds_minor=eligible_refunds,
            earmarked_savings_minor=earmarked_savings,
            pending_income_minor=pending_income,
            debt_proceeds_minor=debt_proceeds,
            realized_balance_minor=realized_balance,
            reconciled_cash_minor=reconciled_cash,
            reconciliation_mismatch=mismatch,
            remaining_obligations_minor=remaining_obligations,
            tomorrow_obligations_minor=tomorrow_obligations,
        )
