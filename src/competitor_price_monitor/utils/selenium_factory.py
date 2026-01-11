from __future__ import annotations

from selenium import webdriver
from selenium.webdriver.chrome.options import Options


def build_chrome_driver(
    *,
    user_agent: str,
    headless: bool,
    page_load_timeout_sec: int,
    chrome_user_data_dir: str | None = None,
    chrome_profile_dir: str | None = None,
) -> webdriver.Chrome:
    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1400,900")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")

    # Reuse real profile (optional)
    if chrome_user_data_dir:
        options.add_argument(f"--user-data-dir={chrome_user_data_dir}")
    if chrome_profile_dir:
        options.add_argument(f"--profile-directory={chrome_profile_dir}")

    # UA rotation
    options.add_argument(f"--user-agent={user_agent}")

    # Locale
    options.add_argument("--lang=ru-RU")
    options.add_argument("--disable-notifications")

    # Stability flags
    options.add_argument("--disable-features=Translate,BackForwardCache")
    options.add_argument("--disable-blink-features=AutomationControlled")

    driver = webdriver.Chrome(options=options)  # Selenium Manager downloads driver if needed
    driver.set_page_load_timeout(page_load_timeout_sec)
    return driver
