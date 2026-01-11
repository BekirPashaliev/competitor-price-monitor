from competitor_price_monitor.parsers.base import BaseParser, ParserSettings
from competitor_price_monitor.utils.user_agents import UserAgentRotator


class DummyParser(BaseParser):
    shop = "dummy"

    def __init__(self, *, settings: ParserSettings):
        super().__init__(settings=settings, ua=UserAgentRotator(seed=1))

    def get_html(self, url: str):
        return "<html><title>ok</title></html>", "ua", 1

    def parse_product(self, *, html: str, url: str, product_name: str):
        return self._build_record(
            url=url,
            product_name=product_name,
            parsed_title="X",
            raw_price_text=None,
            availability_hint=False,
            full_text_for_stock_check="",
        )


class DummyParserMissingPriceAvailable(DummyParser):
    def parse_product(self, *, html: str, url: str, product_name: str):
        return self._build_record(
            url=url,
            product_name=product_name,
            parsed_title="X",
            raw_price_text=None,
            availability_hint=True,
            full_text_for_stock_check="",
        )


def _settings(tmp_path):
    return ParserSettings(
        fetch_mode="requests",
        max_retries=1,
        backoff_base_sec=0.0,
        request_timeout_sec=5.0,
        headless=True,
        selenium_page_load_timeout_sec=10,
        selenium_wait_after_load_sec=0.0,
        save_html_on_error=False,
        html_snapshot_dir=str(tmp_path),
    )


def test_baseparser_out_of_stock_without_price_is_ok(tmp_path):
    p = DummyParser(settings=_settings(tmp_path))
    rec = p.parse_url(url="https://example.com", product_name="XX")
    assert rec.price is None
    assert rec.is_available is False
    assert rec.error is None


def test_baseparser_available_without_price_is_error(tmp_path):
    p = DummyParserMissingPriceAvailable(settings=_settings(tmp_path))
    rec = p.parse_url(url="https://example.com", product_name="XX")
    assert rec.price is None
    assert rec.is_available is False
    assert rec.error_stage == "parse"
    assert rec.error is not None
