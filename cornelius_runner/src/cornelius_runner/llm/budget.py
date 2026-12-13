"""Hard per-run USD ceiling. Spent money is the sum of recorded call costs."""


class BudgetExceeded(Exception):
    """The run has already spent the ceiling. The next model call must not start."""

    def __init__(self, spent_usd: float, ceiling_usd: float) -> None:
        super().__init__(
            f"Budget ceiling reached: spent {spent_usd:.6f} USD of {ceiling_usd:.6f} USD"
        )
        self.spent_usd = spent_usd
        self.ceiling_usd = ceiling_usd


class Budget:
    def __init__(self, ceiling_usd: float) -> None:
        self.ceiling_usd = ceiling_usd
        self.spent_usd = 0.0
        self.total_tokens = 0
        self.calls = 0

    @property
    def exhausted(self) -> bool:
        return self.spent_usd >= self.ceiling_usd

    def ensure_can_spend(self) -> None:
        if self.exhausted:
            raise BudgetExceeded(self.spent_usd, self.ceiling_usd)

    def add(self, *, cost_usd: float, total_tokens: int) -> None:
        self.spent_usd += cost_usd
        self.total_tokens += total_tokens
        self.calls += 1
