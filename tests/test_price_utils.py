from competitor_price_monitor.utils.price import looks_like_out_of_stock, parse_price_to_float


def test_parse_price_spaces_rub():
    assert parse_price_to_float("100 000 руб.") == 100000.0


def test_parse_price_prefix_ot():
    assert parse_price_to_float("от 99 990 ₽") == 99990.0


def test_parse_price_mixed_us_separators():
    assert parse_price_to_float("99,990.50 ₽") == 99990.50


def test_parse_price_mixed_eu_separators():
    assert parse_price_to_float("99.990,50 руб") == 99990.50


def test_parse_price_invalid_returns_none():
    assert parse_price_to_float("цена по запросу") is None


def test_looks_like_out_of_stock_positive():
    assert looks_like_out_of_stock("Нет в наличии") is True


def test_looks_like_out_of_stock_negative():
    assert looks_like_out_of_stock("В наличии: 12 шт.") is False
