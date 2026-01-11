import json

from competitor_price_monitor.parsers.base import ParserSettings
from competitor_price_monitor.parsers.wildberries import WildberriesParser
from competitor_price_monitor.utils.user_agents import UserAgentRotator


def _parser(tmp_path) -> WildberriesParser:
    settings = ParserSettings(
        fetch_mode="requests",
        max_retries=1,
        backoff_base_sec=0.0,
        request_timeout_sec=5.0,
        headless=True,
        selenium_page_load_timeout_sec=10,
        selenium_wait_after_load_sec=0.0,
        save_html_on_error=False,
        html_snapshot_dir=str(tmp_path),
        wb_dest="123586302",
    )
    return WildberriesParser(settings=settings, ua=UserAgentRotator(seed=1))


def test_wb_empty_products_json_sets_error(tmp_path):
    p = _parser(tmp_path)
    rec = p.parse_product(
        html='{"products":[]}',
        url="https://www.wildberries.ru/catalog/1/detail.aspx",
        product_name="XX",
    )
    assert rec.price is None
    assert rec.is_available is False
    assert rec.error_stage is not None


def test_wb_out_of_stock_total_quantity_is_not_error(tmp_path):
    p = _parser(tmp_path)
    payload = {"products": [{"name": "X", "totalQuantity": 0, "sizes": []}]}
    rec = p.parse_product(
        html=json.dumps(payload),
        url="https://www.wildberries.ru/catalog/1/detail.aspx",
        product_name="XX",
    )
    assert rec.price is None
    assert rec.is_available is False
    assert rec.error is None


def test_wb_in_stock_sale_price_u_parses_price(tmp_path):
    p = _parser(tmp_path)
    payload = {"products": [{"name": "X", "totalQuantity": 3, "salePriceU": 1604700, "sizes": []}]}
    rec = p.parse_product(
        html=json.dumps(payload),
        url="https://www.wildberries.ru/catalog/1/detail.aspx",
        product_name="XX",
    )
    assert rec.price == 16047.0
    assert rec.is_available is True
