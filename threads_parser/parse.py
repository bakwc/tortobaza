#!/usr/bin/env python3
import base64
import calendar
import datetime
import json
import os
import random
import socket
import ssl
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zoneinfo

HOST = "127.0.0.1"
PORT = 47221
NETWORK = "threads"
INGEST_URL = "https://sweet-chill.ge/api/social/messages/"
QUERIES_URL = "https://sweet-chill.ge/api/social/search-queries/"
PROCESS_URL = "https://sweet-chill.ge/api/social/networks/threads/process-leads/?potential=true"
POTENTIAL_URL = "https://sweet-chill.ge/api/social/networks/threads/potential-leads/"
CONTEXT_URL = "https://sweet-chill.ge/api/social/messages/{}/context/"
VERIFY_URL = "https://sweet-chill.ge/api/social/networks/threads/verify-leads/"
PROFILE_URL = "https://www.threads.com/@{}"
FLOWWOW_FINANCE_URL = "https://flowwow.com/admin/finance/index"
FLOWWOW_STATEMENT_URL = "https://flowwow.com/admin/finance/makeTransactionModernList"
FLOWWOW_UPLOAD_URL = "https://sweet-chill.ge/api/finance/flowwow-statement/"
FLOWWOW_READY_EXPRESSION = """(() => document.querySelector("#created-from-history") !== null)()"""
WOLT_MERCHANT_URL = "https://merchant.wolt.com/"
WOLT_VENUES_URL = "https://restaurant-api.wolt.com/v1/merchant-admin/venues"
WOLT_CSV_URL = "https://merchant-gateway.wolt.com/merchant-analytics-api/v2/venues/{}/purchases/csv"
WOLT_UPLOAD_URL = "https://sweet-chill.ge/api/crm/wolt-statement/"
WOLT_CSV_HEADER = "Order placed,Order number,Delivery status,Delivery time,Delivery type,Items,POS IDs,Price,Cash Amount,Courier Tip Amount,Currency,Review score,Review comment,Review attributions,Venue"
WOLT_READY_EXPRESSION = """(() => {
  const raw = localStorage.getItem("auth-data");
  if (!raw) {
    return false;
  }
  const auth = JSON.parse(raw);
  return typeof auth.accessToken === "string" && auth.accessToken.length > 0;
})()"""
TBILISI = zoneinfo.ZoneInfo("Asia/Tbilisi")
ERROR_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "error.log")
RESTART_SLEEP_S = 60
SSL_CONTEXT = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
PROFILE_POST_LIMIT = 20
TIMEOUT_MS = 30000
BRIDGE_TIMEOUT_S = 480
SERVER_TIMEOUT_S = 30
SERVER_RETRY_LIMIT = 30
SERVER_RETRY_SLEEP_S = 20
POLL_S = 0.5
POLL_DEADLINE_S = 30
SCROLL_MIN = 540
SCROLL_MAX = 1440
PAUSE_MIN = 1
PAUSE_MAX = 5
COUNT_EXPRESSION = """(() => document.querySelectorAll('a[href*="/post/"] time[datetime]').length)()"""
EXTRACT_EXPRESSION = """(() => {
  const CARD = '[data-pressable-container="true"]';
  const seen = new Set();
  const posts = [];
  for (const link of document.querySelectorAll('a[href*="/post/"]')) {
    const time = link.querySelector("time[datetime]");
    if (!time) {
      continue;
    }
    const card = link.closest(CARD);
    if (!card || card.parentElement.closest(CARD)) {
      continue;
    }
    const url = new URL(link.getAttribute("href"), location.origin).href;
    if (seen.has(url)) {
      continue;
    }
    seen.add(url);
    const username = new URL(url).pathname.split("/")[1].slice(1);
    const author = [...card.querySelectorAll('a[href="/@' + username + '"]')].find(
      (node) => node.closest(CARD) === card,
    );
    let header = link;
    while (!header.contains(author)) {
      header = header.parentElement;
    }
    const tag = header.querySelector('a[href*="serp_type=tags"]');
    const place = [...card.querySelectorAll('a[href*="serp_type=location_tag"]')].find(
      (node) => node.closest(CARD) === card,
    );
    const lines = [];
    for (const span of card.querySelectorAll('span[dir="auto"]')) {
      if (
        span.closest(CARD) !== card ||
        header.contains(span) ||
        span.parentElement.closest('span[dir="auto"], a, button, [role="button"]')
      ) {
        continue;
      }
      let value = "";
      const walker = document.createTreeWalker(span, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const parent = walker.currentNode.parentElement;
        const box = parent.closest("div");
        if (box && span.contains(box) && !parent.closest("a")) {
          continue;
        }
        value += walker.currentNode.textContent;
      }
      value = value.trim();
      if (value) {
        lines.push(value);
      }
    }
    posts.push({
      username: username,
      location: place ? place.innerText.trim() : "",
      topic: tag ? tag.innerText.trim() : "",
      text: lines.join("\\n"),
      datetime: time.getAttribute("datetime"),
      url: url,
    });
  }
  return posts;
})()"""
PROFILE_EXPRESSION = """(() => {
  const title = document.querySelector('meta[property="og:title"]');
  const description = document.querySelector('meta[property="og:description"]');
  return {
    title: title ? title.getAttribute("content").trim() : "",
    description: description ? description.getAttribute("content").trim() : "",
  };
})()"""


def read_line(conn, buffer):
    while b"\n" not in buffer:
        chunk = conn.recv(65536)
        if not chunk:
            raise ConnectionError("bridge closed")
        buffer.extend(chunk)
    line, _, rest = buffer.partition(b"\n")
    buffer.clear()
    buffer.extend(rest)
    return json.loads(line.decode("utf-8"))


def scroll_expression(distance, duration):
    return (
        "(() => {"
        f" const distance = {distance};"
        f" const duration = {duration};"
        " const start = window.scrollY;"
        " const t0 = performance.now();"
        " return new Promise((resolve) => {"
        " function frame(now) {"
        " const t = Math.min(1, (now - t0) / duration);"
        " const eased = t < 0.5 ? 2 * t * t : 1 - ((-2 * t + 2) ** 2) / 2;"
        " window.scrollTo(0, start + distance * eased);"
        " if (t < 1) { requestAnimationFrame(frame); return; }"
        " resolve(window.scrollY > start);"
        " }"
        " requestAnimationFrame(frame);"
        " });"
        "})()"
    )


def take(posts, seen, found, limit):
    added = False
    for post in found:
        if post["url"] in seen:
            continue
        seen.add(post["url"])
        posts.append(post)
        added = True
        if len(posts) == limit:
            break
    return added


def log(message):
    print(message, file=sys.stderr, flush=True)


def log_error(error):
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with open(ERROR_LOG, "a", encoding="utf-8") as handle:
        handle.write(f"\n{stamp}\n")
        traceback.print_exception(type(error), error, error.__traceback__, file=handle)
    log(f"ошибка {error}")


def report(count):
    log(f"найдено {count}")


def call(conn, buffer, counter, method, params):
    request_id = str(counter[0])
    counter[0] += 1
    payload = {"id": request_id, "method": method, "params": params}
    conn.sendall(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
    response = read_line(conn, buffer)
    if not response["ok"]:
        raise RuntimeError(response["error"])
    return response["result"]


def search_day():
    now = datetime.datetime.now(datetime.timezone.utc)
    day = now.date()
    if now.hour < 1:
        day = day - datetime.timedelta(days=1)
    return day


def search_url(query, day, recent: bool):
    params = {
        "after_date": day.isoformat(),
        "q": query,
        "serp_type": "default",
    }
    if recent:
        params["exact_match"] = "false"
        params["filter"] = "recent"
    return "https://www.threads.com/search?" + urllib.parse.urlencode(
        params,
        quote_via=urllib.parse.quote,
    )


def external_id(url):
    path = urllib.parse.urlparse(url).path
    marker = "/post/"
    index = path.find(marker)
    if index < 0:
        raise RuntimeError(url)
    value = path[index + len(marker) :].strip("/")
    if value == "":
        raise RuntimeError(url)
    return value


def message_body(post, query):
    return {
        "source_key": query,
        "source_title": query,
        "external_id": external_id(post["url"]),
        "url": post["url"],
        "text": post["text"],
        "sent_at": post["datetime"],
        "sender_id": "",
        "sender_username": post["username"],
        "location": post["location"],
        "topic": post["topic"],
    }


def read_http(request):
    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(
                request,
                context=SSL_CONTEXT,
                timeout=SERVER_TIMEOUT_S,
            ) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            if error.code != 500 or attempt == SERVER_RETRY_LIMIT:
                raise
            error.close()
            attempt += 1
            log(f"500 {request.full_url} повтор {attempt}")
            time.sleep(SERVER_RETRY_SLEEP_S)
            continue
        except urllib.error.URLError as error:
            if not isinstance(error.reason, TimeoutError) or attempt == SERVER_RETRY_LIMIT:
                raise
        except TimeoutError:
            if attempt == SERVER_RETRY_LIMIT:
                raise
        attempt += 1
        log(f"timeout {request.full_url} повтор {attempt}")


def get_json(url, token):
    request = urllib.request.Request(
        url,
        headers={"Authorization": "Bearer " + token},
        method="GET",
    )
    status, raw = read_http(request)
    if status != 200:
        raise RuntimeError(f"get {status}")
    return json.loads(raw.decode("utf-8"))


def post_json(url, token, body):
    headers = {"Authorization": "Bearer " + token}
    payload = b""
    if body is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    return read_http(request)


def send_batch(token, items):
    status, raw = post_json(
        INGEST_URL,
        token,
        {
            "network": NETWORK,
            "messages": [message_body(post, query) for post, query in items],
        },
    )
    if status != 200:
        raise RuntimeError(f"ingest {status}")
    payload = json.loads(raw.decode("utf-8"))
    log(f"ingest {status} created {payload['created']} skipped {payload['skipped']}")


def process_leads(token):
    log("process-leads")
    status, _raw = post_json(PROCESS_URL, token, None)
    if status != 204:
        raise RuntimeError(f"process {status}")
    log(f"process-leads {status}")


def load_queries(token):
    return get_json(QUERIES_URL, token)


def potential_leads(token):
    return get_json(POTENTIAL_URL, token)


def send_context(token, message_id, context, profile):
    status, _raw = post_json(
        CONTEXT_URL.format(message_id),
        token,
        {"context": context, "profile": profile},
    )
    if status != 204:
        raise RuntimeError(f"context {status}")
    log(f"context {message_id} {status}")


def verify_leads(token):
    log("verify-leads")
    status, _raw = post_json(VERIFY_URL, token, None)
    if status != 204:
        raise RuntimeError(f"verify {status}")
    log(f"verify-leads {status}")


def months_ago(day, months):
    month = day.month - months
    year = day.year
    while month <= 0:
        month += 12
        year -= 1
    last = calendar.monthrange(year, month)[1]
    return datetime.date(year, month, min(day.day, last))


def flowwow_period():
    today = datetime.datetime.now(TBILISI).date()
    return months_ago(today, 2), today


def flowwow_download_expression(created_from, created_to):
    return (
        """(() => {
  const xhr = new XMLHttpRequest();
  xhr.open("POST", %s, false);
  xhr.setRequestHeader("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8");
  xhr.overrideMimeType("text/plain; charset=x-user-defined");
  xhr.send(%s);
  const raw = xhr.responseText;
  let binary = "";
  for (let i = 0; i < raw.length; i++) {
    binary += String.fromCharCode(raw.charCodeAt(i) & 0xff);
  }
  return {status: xhr.status, b64: btoa(binary)};
})()"""
        % (
            json.dumps(FLOWWOW_STATEMENT_URL),
            json.dumps("created-from=" + created_from + "&created-to=" + created_to),
        )
    )


def wait_flowwow_finance(conn, buffer, counter, tab_id):
    deadline = time.monotonic() + POLL_DEADLINE_S
    while True:
        result = call(
            conn,
            buffer,
            counter,
            "tabs.evaluate",
            {
                "tabId": tab_id,
                "expression": FLOWWOW_READY_EXPRESSION,
                "timeoutMs": TIMEOUT_MS,
            },
        )
        if result["value"]:
            return
        if time.monotonic() >= deadline:
            close_tab(conn, buffer, counter, tab_id)
            raise RuntimeError("flowwow finance page")
        time.sleep(POLL_S)


def download_flowwow_statement(conn, buffer, counter):
    created_from, created_to = flowwow_period()
    log(f"flowwow {created_from.isoformat()} {created_to.isoformat()}")
    created = call(
        conn,
        buffer,
        counter,
        "tabs.create",
        {"url": FLOWWOW_FINANCE_URL, "active": True},
    )
    tab_id = created["id"]
    wait_flowwow_finance(conn, buffer, counter, tab_id)
    result = call(
        conn,
        buffer,
        counter,
        "tabs.evaluate",
        {
            "tabId": tab_id,
            "expression": flowwow_download_expression(
                created_from.isoformat(),
                created_to.isoformat(),
            ),
            "timeoutMs": TIMEOUT_MS,
        },
    )
    close_tab(conn, buffer, counter, tab_id)
    payload = result["value"]
    if payload["status"] != 200:
        raise RuntimeError(f"flowwow download {payload['status']}")
    data = base64.b64decode(payload["b64"])
    if data[:2] != b"PK":
        raise RuntimeError("flowwow download is not xlsx")
    return data


def post_flowwow_statement(token, data):
    boundary = uuid.uuid4().hex
    filename = "flowwow.xlsx"
    body = (
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n"
            "\r\n"
        ).encode("utf-8")
        + data
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    request = urllib.request.Request(
        FLOWWOW_UPLOAD_URL,
        data=body,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
        },
        method="POST",
    )
    status, raw = read_http(request)
    if status != 200:
        raise RuntimeError(f"flowwow upload {status}")
    payload = json.loads(raw.decode("utf-8"))
    log(f"flowwow upload created {payload['created']} skipped {payload['skipped']}")


def sync_flowwow_statement(conn, buffer, counter, token):
    data = download_flowwow_statement(conn, buffer, counter)
    post_flowwow_statement(token, data)


def wolt_period():
    start, today = flowwow_period()
    return start, today + datetime.timedelta(days=1)


def wolt_venues_expression():
    return (
        """(() => {
  const auth = JSON.parse(localStorage.getItem("auth-data"));
  const xhr = new XMLHttpRequest();
  xhr.open("GET", %s, false);
  xhr.setRequestHeader("Accept", "application/json, text/plain, */*");
  xhr.setRequestHeader("Authorization", "Bearer " + auth.accessToken);
  xhr.send(null);
  return {status: xhr.status, text: xhr.responseText};
})()"""
        % json.dumps(WOLT_VENUES_URL)
    )


def wolt_csv_expression(venue_id, start_date, end_date):
    url = WOLT_CSV_URL.format(venue_id) + "?" + urllib.parse.urlencode(
        {"start_date": start_date, "end_date": end_date}
    )
    return (
        """(() => {
  const auth = JSON.parse(localStorage.getItem("auth-data"));
  const xhr = new XMLHttpRequest();
  xhr.open("GET", %s, false);
  xhr.setRequestHeader("Accept", "application/json, text/plain, */*");
  xhr.setRequestHeader("Accept-Language", "en");
  xhr.setRequestHeader("Authorization", "Bearer " + auth.accessToken);
  xhr.send(null);
  return {status: xhr.status, text: xhr.responseText};
})()"""
        % json.dumps(url)
    )


def wait_wolt_merchant(conn, buffer, counter, tab_id):
    deadline = time.monotonic() + POLL_DEADLINE_S
    while True:
        result = call(
            conn,
            buffer,
            counter,
            "tabs.evaluate",
            {
                "tabId": tab_id,
                "expression": WOLT_READY_EXPRESSION,
                "timeoutMs": TIMEOUT_MS,
            },
        )
        if result["value"]:
            return
        if time.monotonic() >= deadline:
            close_tab(conn, buffer, counter, tab_id)
            raise RuntimeError("wolt merchant page")
        time.sleep(POLL_S)


def download_wolt_statement(conn, buffer, counter):
    start_date, end_date = wolt_period()
    log(f"wolt {start_date.isoformat()} {end_date.isoformat()}")
    created = call(
        conn,
        buffer,
        counter,
        "tabs.create",
        {"url": WOLT_MERCHANT_URL, "active": True},
    )
    tab_id = created["id"]
    wait_wolt_merchant(conn, buffer, counter, tab_id)
    venues_result = call(
        conn,
        buffer,
        counter,
        "tabs.evaluate",
        {
            "tabId": tab_id,
            "expression": wolt_venues_expression(),
            "timeoutMs": TIMEOUT_MS,
        },
    )
    venues_payload = venues_result["value"]
    if venues_payload["status"] != 200:
        close_tab(conn, buffer, counter, tab_id)
        raise RuntimeError(f"wolt venues {venues_payload['status']}")
    venues = json.loads(venues_payload["text"])["results"]
    if len(venues) != 1:
        close_tab(conn, buffer, counter, tab_id)
        raise RuntimeError(f"wolt venues {len(venues)}")
    venue_id = venues[0]["id"]
    csv_result = call(
        conn,
        buffer,
        counter,
        "tabs.evaluate",
        {
            "tabId": tab_id,
            "expression": wolt_csv_expression(
                venue_id,
                start_date.isoformat(),
                end_date.isoformat(),
            ),
            "timeoutMs": TIMEOUT_MS,
        },
    )
    close_tab(conn, buffer, counter, tab_id)
    payload = csv_result["value"]
    if payload["status"] != 200:
        raise RuntimeError(f"wolt download {payload['status']}")
    data = payload["text"].encode("utf-8")
    header = payload["text"].split("\n", 1)[0].strip()
    if header != WOLT_CSV_HEADER:
        raise RuntimeError("wolt download is not csv")
    return data


def post_wolt_statement(token, data):
    boundary = uuid.uuid4().hex
    filename = "wolt.csv"
    body = (
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: text/csv\r\n"
            "\r\n"
        ).encode("utf-8")
        + data
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    request = urllib.request.Request(
        WOLT_UPLOAD_URL,
        data=body,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
        },
        method="POST",
    )
    status, raw = read_http(request)
    if status != 200:
        raise RuntimeError(f"wolt upload {status}")
    payload = json.loads(raw.decode("utf-8"))
    log(
        f"wolt upload created {payload['created']} skipped {payload['skipped']} rejected {payload['rejected']}"
    )


def sync_wolt_statement(conn, buffer, counter, token):
    data = download_wolt_statement(conn, buffer, counter)
    post_wolt_statement(token, data)


def flowwow_slot(now):
    local = now.astimezone(TBILISI)
    if local.hour >= 22:
        return local.date(), 22
    if local.hour >= 10:
        return local.date(), 10
    previous = local.date() - datetime.timedelta(days=1)
    return previous, 22


def load_tab(conn, buffer, counter, url, label, run):
    while True:
        log(f"{label} {url}")
        created = call(conn, buffer, counter, "tabs.create", {"url": url, "active": True})
        tab_id = created["id"]
        try:
            return run(tab_id)
        except RuntimeError as error:
            if str(error) != "timeout":
                raise
            close_tab(conn, buffer, counter, tab_id)
            log(f"таймаут {url}")


def collect(conn, buffer, counter, url, limit):
    def run(tab_id):
        return collect_posts(conn, buffer, counter, tab_id, limit)

    return load_tab(conn, buffer, counter, url, "вкладка", run)


def collect_posts(conn, buffer, counter, tab_id, limit):
    deadline = time.monotonic() + POLL_DEADLINE_S
    count = 0
    while count == 0:
        if time.monotonic() >= deadline:
            log("постов нет")
            return tab_id, []
        result = call(
            conn,
            buffer,
            counter,
            "tabs.evaluate",
            {
                "tabId": tab_id,
                "expression": COUNT_EXPRESSION,
                "timeoutMs": TIMEOUT_MS,
            },
        )
        count = result["value"]
        if count == 0:
            time.sleep(POLL_S)
    posts = []
    seen = set()
    result = call(
        conn,
        buffer,
        counter,
        "tabs.evaluate",
        {
            "tabId": tab_id,
            "expression": EXTRACT_EXPRESSION,
            "timeoutMs": TIMEOUT_MS,
        },
    )
    take(posts, seen, result["value"], limit)
    report(len(posts))
    stuck = 0
    while len(posts) < limit:
        time.sleep(random.uniform(PAUSE_MIN, PAUSE_MAX))
        moved = call(
            conn,
            buffer,
            counter,
            "tabs.evaluate",
            {
                "tabId": tab_id,
                "expression": scroll_expression(
                    random.randint(SCROLL_MIN, SCROLL_MAX),
                    random.randint(300, 1200),
                ),
                "timeoutMs": TIMEOUT_MS,
            },
        )
        result = call(
            conn,
            buffer,
            counter,
            "tabs.evaluate",
            {
                "tabId": tab_id,
                "expression": EXTRACT_EXPRESSION,
                "timeoutMs": TIMEOUT_MS,
            },
        )
        added = take(posts, seen, result["value"], limit)
        report(len(posts))
        if moved["value"] or added:
            stuck = 0
            continue
        stuck += 1
        if stuck == 2:
            log("лента остановилась")
            break
    return tab_id, posts


def collect_context(conn, buffer, counter, url):
    def run(tab_id):
        deadline = time.monotonic() + POLL_DEADLINE_S
        count = 0
        while count == 0:
            if time.monotonic() >= deadline:
                log("постов нет")
                close_tab(conn, buffer, counter, tab_id)
                return []
            result = call(
                conn,
                buffer,
                counter,
                "tabs.evaluate",
                {
                    "tabId": tab_id,
                    "expression": COUNT_EXPRESSION,
                    "timeoutMs": TIMEOUT_MS,
                },
            )
            count = result["value"]
            if count == 0:
                time.sleep(POLL_S)
        result = call(
            conn,
            buffer,
            counter,
            "tabs.evaluate",
            {
                "tabId": tab_id,
                "expression": EXTRACT_EXPRESSION,
                "timeoutMs": TIMEOUT_MS,
            },
        )
        close_tab(conn, buffer, counter, tab_id)
        return [
            {
                "username": post["username"],
                "text": post["text"],
                "sent_at": post["datetime"],
                "url": post["url"],
            }
            for post in result["value"]
        ]

    return load_tab(conn, buffer, counter, url, "контекст", run)


def profile_posts(found, username):
    posts = []
    for post in found:
        if post["username"] != username:
            continue
        posts.append(
            {
                "text": post["text"],
                "sent_at": post["datetime"],
                "url": post["url"],
            }
        )
        if len(posts) == PROFILE_POST_LIMIT:
            break
    return posts


def read_profile(conn, buffer, counter, tab_id):
    result = call(
        conn,
        buffer,
        counter,
        "tabs.evaluate",
        {
            "tabId": tab_id,
            "expression": PROFILE_EXPRESSION,
            "timeoutMs": TIMEOUT_MS,
        },
    )
    return result["value"]


def collect_profile(conn, buffer, counter, username):
    url = PROFILE_URL.format(username)

    def run(tab_id):
        deadline = time.monotonic() + POLL_DEADLINE_S
        count = 0
        while count == 0:
            if time.monotonic() >= deadline:
                log("постов нет")
                profile = read_profile(conn, buffer, counter, tab_id)
                close_tab(conn, buffer, counter, tab_id)
                return {
                    "title": profile["title"],
                    "description": profile["description"],
                    "posts": [],
                }
            result = call(
                conn,
                buffer,
                counter,
                "tabs.evaluate",
                {
                    "tabId": tab_id,
                    "expression": COUNT_EXPRESSION,
                    "timeoutMs": TIMEOUT_MS,
                },
            )
            count = result["value"]
            if count == 0:
                time.sleep(POLL_S)
        profile = read_profile(conn, buffer, counter, tab_id)
        result = call(
            conn,
            buffer,
            counter,
            "tabs.evaluate",
            {
                "tabId": tab_id,
                "expression": EXTRACT_EXPRESSION,
                "timeoutMs": TIMEOUT_MS,
            },
        )
        close_tab(conn, buffer, counter, tab_id)
        return {
            "title": profile["title"],
            "description": profile["description"],
            "posts": profile_posts(result["value"], username),
        }

    return load_tab(conn, buffer, counter, url, "профиль", run)


def close_tab(conn, buffer, counter, tab_id):
    call(conn, buffer, counter, "tabs.close", {"tabId": tab_id})
    log(f"вкладка закрыта {tab_id}")


def run_cycle(conn, buffer, counter, token, queries, kind):
    day = search_day()
    log(f"{kind} {day.isoformat()}")
    sent = set()
    batch = []
    for query in queries:
        log(f"поиск {query['query']}")
        tab_id, posts = collect(
            conn,
            buffer,
            counter,
            search_url(query["query"], day, query["recent"]),
            query["post_limit"],
        )
        for post in posts:
            if post["url"] in sent:
                log(f"уже был {post['url']}")
                continue
            sent.add(post["url"])
            batch.append((post, query["query"]))
        close_tab(conn, buffer, counter, tab_id)
    send_batch(token, batch)
    process_leads(token)
    for lead in potential_leads(token):
        context = collect_context(conn, buffer, counter, lead["url"])
        profile = collect_profile(conn, buffer, counter, lead["sender_username"])
        send_context(token, lead["id"], context, profile)
        time.sleep(random.uniform(PAUSE_MIN, PAUSE_MAX))
    verify_leads(token)


def cycle_pause():
    pause = random.uniform(150, 210)
    log(f"сон {round(pause)} с")
    time.sleep(pause)


def run_forever(token):
    conn = socket.create_connection((HOST, PORT))
    conn.settimeout(BRIDGE_TIMEOUT_S)
    buffer = bytearray()
    counter = [1]
    last_flowwow_slot = None
    while True:
        slot = flowwow_slot(datetime.datetime.now(datetime.timezone.utc))
        if slot != last_flowwow_slot:
            sync_flowwow_statement(conn, buffer, counter, token)
            sync_wolt_statement(conn, buffer, counter, token)
            last_flowwow_slot = slot
        queries = load_queries(token)
        heavy = [row for row in queries if row["kind"] == "heavy"]
        light = [row for row in queries if row["kind"] == "light"]
        run_cycle(conn, buffer, counter, token, heavy, "тяжёлый")
        for _ in range(random.randint(2, 3)):
            cycle_pause()
            slot = flowwow_slot(datetime.datetime.now(datetime.timezone.utc))
            if slot != last_flowwow_slot:
                sync_flowwow_statement(conn, buffer, counter, token)
                sync_wolt_statement(conn, buffer, counter, token)
                last_flowwow_slot = slot
            run_cycle(conn, buffer, counter, token, light, "лёгкий")
        cycle_pause()
        slot = flowwow_slot(datetime.datetime.now(datetime.timezone.utc))
        if slot != last_flowwow_slot:
            sync_flowwow_statement(conn, buffer, counter, token)
            sync_wolt_statement(conn, buffer, counter, token)
            last_flowwow_slot = slot


def main():
    token = os.environ["SOCIAL_INGEST_TOKEN"]
    while True:
        try:
            run_forever(token)
        except Exception as error:
            log_error(error)
            time.sleep(RESTART_SLEEP_S)


if __name__ == "__main__":
    main()
