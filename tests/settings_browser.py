"""Run with ARCADE_TEST_MODE=1 launcher already serving on ports 8080–8082."""
from playwright.sync_api import sync_playwright, expect


def smoke():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 720})
        errors = []
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.set_default_timeout(4000)
        page.goto('http://127.0.0.1:8080/')
        page.wait_for_function("async()=> (await (await fetch('/api/health')).json()).ready")
        assert page.request.get('http://127.0.0.1:8080/api/update').json()['state'] == 'disabled'
        page.keyboard.press('ArrowLeft')
        page.keyboard.press('Enter')
        expect(page.locator('#settings')).to_be_visible()
        page.locator('#scan-wifi').click()
        expect(page.locator('#wifi-info')).to_contain_text('Scan unavailable')
        page.keyboard.press('Escape')
        fake_name = '<strong>Home</strong>'
        page.route('**/api/wifi', lambda r: r.fulfill(json={'networks': [fake_name]})
                   if r.request.post_data_json['action'] == 'scan' else r.fulfill(status=503))
        page.keyboard.press('Enter')
        expect(page.locator('#networks button')).to_have_text(fake_name)
        page.keyboard.press('Enter')
        page.keyboard.press('ArrowDown')
        for _ in range(8):
            page.keyboard.press('Enter')
        expect(page.locator('#wifi-password')).to_have_value('q' * 8)
        assert page.locator('#wifi-password').get_attribute('type') == 'password'
        for _ in range(3):
            page.keyboard.press('ArrowDown')
        page.keyboard.press('Enter')
        expect(page.locator('#wifi-info')).to_contain_text('Could not connect')
        expect(page.locator('#wifi-password')).to_have_value('')
        page.keyboard.press('Escape')
        actions = []

        def update(route):
            if route.request.method == 'POST':
                actions.append(route.request.post_data_json['action'])
                route.fulfill(status=503)
            else:
                route.fulfill(json={'state': 'ready', 'current': '1.0.0', 'version': '1.1.0'})

        page.route('**/api/update', update)
        page.locator('#activate-update').click()
        page.keyboard.press('Enter')  # Defaults to Cancel
        assert not actions
        page.locator('#activate-update').click()
        page.keyboard.press('ArrowRight')
        page.keyboard.press('Enter')
        expect(page.locator('#update-error')).to_contain_text('Could not start')
        assert actions == ['activate']
        page.keyboard.press('Escape')
        page.keyboard.press('Enter')
        expect(page.locator('#game')).to_be_visible()
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    smoke()
