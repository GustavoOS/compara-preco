"""Money value parsing and validation rules for Brazilian price inputs."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def parse_money(value: str) -> int:
    """Convert a positive Brazilian/decimal currency string to integer cents."""
    normalized = value.strip().replace("R$", "").replace(" ", "")
    if "," in normalized:
        normalized = normalized.replace(".", "").replace(",", ".")
    try:
        amount = Decimal(normalized)
        if not amount.is_finite():
            raise InvalidOperation
        cents = int(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)
    except (InvalidOperation, ValueError, OverflowError) as error:
        raise ValueError("Informe um preço válido, por exemplo 249,90.") from error
    if cents <= 0:
        raise ValueError("O preço desejado deve ser maior que zero.")
    return cents
