"""Exact multiples of a positive JSON number, even with large exponents."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import gcd


@dataclass(frozen=True)
class Step:
    """coefficient * 10**exponent with no trailing zero in the coefficient."""

    coefficient: int
    exponent: int

    @classmethod
    def from_number(cls, value: Decimal | float) -> Step:
        """Canonicalize a validated positive step without expanding its exponent."""
        # Direct Document callers may use floats. Interpret their JSON spelling.
        decimal = Decimal(str(value)) if isinstance(value, float) else Decimal(value)
        _, digits, exponent = decimal.as_tuple()
        # Avoid Decimal.normalize(), which rounds under the current context.
        end = len(digits)
        while digits[end - 1] == 0:
            end -= 1
        coefficient = int(Decimal((0, digits[:end], 0)))
        return cls(coefficient, exponent + len(digits) - end)

    def on_integers(self) -> Step:
        # For a reduced p/q, the allowed integers are exactly the multiples of p.
        if self.exponent >= 0:
            return self
        n = self.coefficient
        # gcd(n, 10**k) == gcd(n, 10**k mod n). Keep even a tiny step compact.
        common = gcd(n, pow(10, -self.exponent, n))
        return Step(n // common, 0)

    def divides(self, other: Step) -> bool:
        shift = other.exponent - self.exponent
        # A negative shift would require a trailing zero in the other coefficient.
        if shift < 0:
            return False
        scale = pow(10, shift, self.coefficient)
        return (other.coefficient * scale) % self.coefficient == 0
