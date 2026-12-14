"""Optional local Chromium smoke test; uses disposable synthetic workspace."""
import os,sys,tempfile,subprocess,time,urllib.request,socket
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    env={**os.environ,'CREATORVAULT_DATA':d,'CREATORVAULT_SECURE_COOKIE':'0'}
    server=subprocess.Popen([sys.executable,'-m','uvicorn','main:app','--host','127.0.0.1','--port',str(port),'--workers','1'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url+'/healthz',timeout=1).close();break
            except Exception:time.sleep(.1)
        else:raise RuntimeError('Server did not start')
        with sync_playwright() as p:
            executable=os.getenv('CV_CHROMIUM_PATH') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None)
            browser=p.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900});page.set_default_timeout(7000)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url);page.locator('#f-key').fill((Path(d)/'setup-key.txt').read_text());page.locator('#f-name').fill('Demo Owner');page.locator('#f-email').fill('demo@example.com');page.locator('#f-password').fill('DemoPassword123!');page.locator('#authForm button').click();page.locator('#app').wait_for(state='visible');page.get_by_role('button',name='＋ Add influencer').click()
            page.locator('#f-name').fill('Demo Fashion');page.locator('#f-instagram').fill('@demo_fashion');page.locator('#f-category').fill('Fashion');page.locator('#addCustom').click();page.locator('.custom-key').fill('Manager');page.locator('.custom-value').fill('Demo Manager');page.get_by_role('button',name='Save profile').click();page.get_by_text('Demo Fashion',exact=True).wait_for()
            page.locator('#nav button[data-page="conflicts"]').click();page.get_by_text('No issues reported in the latest completed runs.').wait_for();page.locator('#nav button[data-page="team"]').click();page.locator('#inviteForm #f-email').fill('viewer@example.com');page.locator('#inviteForm button').click();page.locator('#inviteLink').wait_for()
            page.locator('#nav button[data-page="backups"]').click();page.get_by_role('button',name='Create backup now').click();page.locator('a[href*="/download"]').first.wait_for()
            mobile=browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,device_scale_factor=2);mobile.on('pageerror',lambda e:errors.append(str(e)));mobile.goto(url);mobile.locator('#f-email').fill('demo@example.com');mobile.locator('#f-password').fill('DemoPassword123!');mobile.locator('#authForm button').click();mobile.locator('#app').wait_for(state='visible');mobile.get_by_text('Demo Fashion',exact=True).wait_for();mobile.locator('#menuBtn').click();mobile.locator('#nav button[data-page="review"]').click();mobile.get_by_role('heading',name='Category review').wait_for();assert not errors,errors
            print('Desktop and 390px mobile Chromium smoke tests passed.');browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=5)
        except subprocess.TimeoutExpired:server.kill();server.wait()
