"""Bound manual installment work and conserve the purchase total in cents."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError

MAX_INSTALLMENTS = 120


def validate_installment_count(count, *, allow_zero=False):
    if (
        isinstance(count, bool)
        or not isinstance(count, int)
        or not (0 if allow_zero else 1) <= count <= MAX_INSTALLMENTS
    ):
        raise ValidationError(f'Informe entre {0 if allow_zero else 1} e {MAX_INSTALLMENTS} parcelas.')
    return count


def installment_values(total, count):
    validate_installment_count(count)
    try:
        value = Decimal(str(total))
        if not value.is_finite():
            raise ValueError
        rounded = value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        if rounded != value:
            raise ValueError
        cents = int(abs(rounded) * 100)
    except InvalidOperation, TypeError, ValueError, OverflowError:
        raise ValidationError('Informe um valor finito com até duas casas decimais.') from None
    base, remainder = divmod(cents, count)
    sign = -1 if value < 0 else 1
    # Put the extra cents at the end; installments differ by at most one cent.
    return tuple(Decimal(sign * (base + (index >= count - remainder))) / 100 for index in range(count))
