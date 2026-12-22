"""Ephemeral Chromium target. Page resources are fulfilled by the checked HTTP loader."""

import asyncio, json, time, base64, tempfile, subprocess, urllib.request
from pathlib import Path
from websockets.asyncio.client import connect


async def capture(url, resource, options, stats):
    if not options:
        return await local(url, resource, stats)
    with tempfile.TemporaryDirectory() as folder:
        args = [
            options["executable_path"],
            *options["args"],
            "--headless",
            "--no-sandbox",
            "--remote-debugging-port=0",
            "--user-data-dir=" + folder,
            "--proxy-server=http://127.0.0.1:1",
            "--proxy-bypass-list=<-loopback>",
            "--disable-extensions",
            "--disable-sync",
            "about:blank",
        ]
        proc = subprocess.Popen(
            args,
            env=options["env"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            portfile = Path(folder) / "DevToolsActivePort"
            async with asyncio.timeout(12):
                while not portfile.exists() or not portfile.stat().st_size:
                    if proc.poll() is not None:
                        raise RuntimeError("Chromium failed to start")
                    await asyncio.sleep(0.05)
            port = int(portfile.read_text().splitlines()[0])
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/json/list", timeout=4
            ) as resp:
                page = next(x for x in json.load(resp) if x["type"] == "page")
            async with connect(
                page["webSocketDebuggerUrl"], max_size=8 * 1024**2
            ) as ws:
                return await render(ws, url, resource, stats)
        finally:
            proc.terminate()
            try:
                proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


async def render(ws, url, resource, stats):
    pending = {}
    sequence = 0
    tasks = set()
    loaded = asyncio.Event()

    async def call(method, **params):
        nonlocal sequence
        sequence += 1
        n = sequence
        fut = pending[n] = asyncio.get_running_loop().create_future()
        try:
            await ws.send(json.dumps(dict(id=n, method=method, params=params)))
            return await asyncio.wait_for(fut, 18)
        finally:
            pending.pop(n, None)

    async def fulfill(event):
        nonlocal budget
        req = event["request"]
        rid = event["requestId"]
        try:
            if (
                req["method"] != "GET"
                or event["resourceType"]
                not in ("Document", "Stylesheet", "Image", "Font", "Script")
                or budget <= 0
                or time.monotonic() - start > 14
            ):
                raise ValueError()
            budget -= 1
            body, mime, _ = await resource(req["url"])
            headers = [
                dict(name="content-type", value=mime),
                dict(name="access-control-allow-origin", value="*"),
            ]
            await call(
                "Fetch.fulfillRequest",
                requestId=rid,
                responseCode=200,
                responseHeaders=headers,
                body=base64.b64encode(body).decode(),
            )
        except Exception:
            try:
                await call(
                    "Fetch.failRequest", requestId=rid, errorReason="BlockedByClient"
                )
            except Exception:
                pass

    async def reader():
        async for raw in ws:
            m = json.loads(raw)
            if "id" in m:
                f = pending.get(m["id"])
                if f and not f.done():
                    if m.get("error"):
                        f.set_exception(RuntimeError("Chromium command failed"))
                    else:
                        f.set_result(m.get("result", {}))
            elif m.get("method") == "Fetch.requestPaused":
                task = asyncio.create_task(fulfill(m["params"]))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            elif m.get("method") == "Page.loadEventFired":
                loaded.set()

    listener = asyncio.create_task(reader())
    start = time.monotonic()
    budget = 0
    shots = []
    try:
        await call("Page.enable")
        await call("Network.setBypassServiceWorker", bypass=True)
        await call("Fetch.enable", patterns=[dict(urlPattern="*")])
        for width, height in [(1366, 850), (390, 844)]:
            await call(
                "Emulation.setDeviceMetricsOverride",
                width=width,
                height=height,
                mobile=width < 500,
                deviceScaleFactor=1,
            )
            start = time.monotonic()
            budget = 85
            loaded.clear()
            await call("Page.navigate", url=url)
            try:
                await asyncio.wait_for(loaded.wait(), 14)
            except asyncio.TimeoutError:
                pass
            await asyncio.sleep(0.8)
            details = await call(
                "Runtime.evaluate", expression="(" + stats + ")()", returnByValue=True
            )
            item = details["result"]["value"]
            image = await call("Page.captureScreenshot", format="jpeg", quality=65)
            item.update(
                width=width,
                seconds=round(time.monotonic() - start, 1),
                image="data:image/jpeg;base64," + image["data"],
            )
            shots.append(item)
        return shots
    finally:
        listener.cancel()
        for task in tasks:
            task.cancel()
        await asyncio.gather(listener, *tasks, return_exceptions=True)


async def local(url, resource, stats):
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            shots = []
            for width, height in [(1366, 850), (390, 844)]:
                ctx = await browser.new_context(
                    viewport=dict(width=width, height=height),
                    is_mobile=width < 500,
                    service_workers="block",
                    accept_downloads=False,
                )
                await ctx.route_web_socket("**/*", lambda ws: ws.close())
                page = await ctx.new_page()
                start = time.monotonic()
                budget = 85

                async def route(req):
                    nonlocal budget
                    r = req.request
                    if (
                        r.method != "GET"
                        or r.resource_type
                        not in ("document", "stylesheet", "image", "font", "script")
                        or budget <= 0
                        or time.monotonic() - start > 14
                    ):
                        return await req.abort()
                    budget -= 1
                    try:
                        body, mime, _ = await resource(r.url)
                        await req.fulfill(
                            body=body,
                            content_type=mime,
                            headers={"Access-Control-Allow-Origin": "*"},
                        )
                    except Exception:
                        try:
                            await req.abort()
                        except Exception:
                            pass

                await ctx.route("**/*", route)
                try:
                    await page.goto(url, wait_until="load", timeout=16000)
                except Exception:
                    if not await page.locator("body").count():
                        raise
                await page.wait_for_timeout(800)
                item = await page.evaluate(stats)
                image = await page.screenshot(type="jpeg", quality=65, timeout=6000)
                item.update(
                    width=width,
                    seconds=round(time.monotonic() - start, 1),
                    image="data:image/jpeg;base64," + base64.b64encode(image).decode(),
                )
                shots.append(item)
                await ctx.close()
            return shots
        finally:
            await browser.close()
