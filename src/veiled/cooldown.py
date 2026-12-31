from __future__ import annotations


class Cooldown:
    """Allows ``rate`` uses in ``per`` seconds."""

    def __init__(self, rate: float, per: float) -> None:
        self.rate = int(rate)
        self.per = float(per)
        if self.rate < 1 or self.per <= 0:
            raise ValueError("A cooldown needs a rate of at least 1 and a time above 0.")
        self._started = 0.0
        self._used = 0

    def get_tokens(self, current: float) -> int:
        """Return how many uses are left."""
        return self.rate if self.is_expired(current) else self.rate - self._used

    def get_retry_after(self, current: float) -> float:
        """Return the seconds until the next use, or 0."""
        return 0.0 if self.get_tokens(current) > 0 else self._started + self.per - current

    def update_rate_limit(self, current: float) -> float | None:
        """Use the cooldown once. Return the seconds to wait if no use is left."""
        if self.is_expired(current):
            self._started = current
            self._used = 0
        if self._used >= self.rate:
            return self.get_retry_after(current)
        self._used += 1
        return None

    def is_expired(self, current: float) -> bool:
        """Return whether the time of the last uses is over."""
        return self._used == 0 or current >= self._started + self.per

    def reset(self) -> None:
        """Give every use back."""
        self._used = 0

    def copy(self) -> Cooldown:
        """Return an unused cooldown with the same limits."""
        return Cooldown(self.rate, self.per)

    def __repr__(self) -> str:
        return f"<Cooldown rate={self.rate} per={self.per}>"
