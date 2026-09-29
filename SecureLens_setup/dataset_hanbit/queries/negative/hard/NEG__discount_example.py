def apply_coupon(price, rate):
    """쿠폰 할인율을 적용한 가격을 반환한다."""
    if not 0 <= rate <= 1:
        raise ValueError("rate must be between 0 and 1")
    return int(price * (1 - rate))


print(apply_coupon(30000, 0.1))
