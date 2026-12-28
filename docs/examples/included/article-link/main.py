"""Article from a link: the title and the main text of a web page. Standard library only (certifi is used when it is there).

Only http and https, only public addresses: every address a name resolves to is checked, the connection goes to the checked
address, and every redirect is checked again. At most 5 MB and 20 seconds.
"""
import gzip
import http.client
import io
import ipaddress
import os
import re
import socket
import ssl
import threading
import time
import urllib.parse
from html.parser import HTMLParser

MAX_BYTES, MAX_SECONDS, MAX_REDIRECTS, MAX_TEXT = 5 * 1024 * 1024, 20, 5, 20000
NOT_PUBLIC = "This address is on your computer or in a local network. Only public web pages can be opened."
NO_ARTICLE = "No article text was found on this page."
CANNOT = "Could not open this address. Check the link and that the plugin may use the network."
SLOW = "The page took too long to answer."
BIG = "The page is larger than 5 MB."


def allowed(ip):
    """True for a public address: not this computer, not a local or private network."""
    a = ipaddress.ip_address(ip.split("%")[0])
    if a.version == 6:
        if a.ipv4_mapped:
            a = a.ipv4_mapped
        elif a.sixtofour or a.teredo or a in ipaddress.ip_network("64:ff9b::/96") or a in ipaddress.ip_network("::/96"):
            return False   # IPv4 inside IPv6: not needed for any public page, and a way to reach a local one
    return a.is_global and not (a.is_multicast or a.is_reserved or a.is_unspecified)


def address_of(url):
    """(parts, port, checked IP) of a link, or ValueError."""
    u = urllib.parse.urlsplit(url)
    if u.scheme.lower() not in ("http", "https"):
        raise ValueError("Only http and https links can be opened.")
    try:
        host, port = u.hostname, u.port or (443 if u.scheme.lower() == "https" else 80)
        if not host:
            raise ValueError
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError):   # UnicodeError of a bad name is a ValueError
        raise ValueError(CANNOT)
    ips = [f[4][0] for f in found]
    if not ips or not all(allowed(ip) for ip in ips):
        raise ValueError(NOT_PUBLIC)
    return u, port, ips[0]


def context():
    c = ssl.create_default_context()
    try:
        import certifi
        c.load_verify_locations(certifi.where())
    except (ImportError, OSError, ssl.SSLError):
        pass
    return c


def request(url, deadline):
    """One request without following redirects: (status, headers, body)."""
    u, port, ip = address_of(url)
    secure = u.scheme.lower() == "https"
    left = deadline - time.monotonic()
    if left <= 0:
        raise ValueError(SLOW)
    conn = (http.client.HTTPSConnection if secure else http.client.HTTPConnection)(u.hostname, port, timeout=left)
    raw = late = None
    try:
        raw = socket.create_connection((ip, port), timeout=left)   # the checked address, not a second look-up
        cut = raw.dup()   # a server that trickles bytes never trips the socket timeout: this one does
        late = threading.Timer(left, lambda: _shut(cut))
        late.daemon = True
        late.start()
        conn.sock = context().wrap_socket(raw, server_hostname=u.hostname) if secure else raw
        path = urllib.parse.quote(u.path or "/", safe="/%:@!$&'()*+,;=-._~[]")
        if u.query:
            path += "?" + urllib.parse.quote(u.query, safe="/%:@!$&'()*+,;=-._~?[]")
        conn.request("GET", path, headers={"User-Agent": "Mozilla/5.0 (compatible; article reader)", "Accept": "text/html,application/xhtml+xml,text/plain",
                                           "Accept-Encoding": "identity", "Connection": "close"})
        r = conn.getresponse()
        body = bytearray()
        if r.status == 200:
            while True:
                part = r.read1(65536)
                if not part:
                    break
                body += part
                if len(body) > MAX_BYTES:
                    raise ValueError(BIG)
                if time.monotonic() > deadline:
                    raise ValueError(SLOW)
        if time.monotonic() > deadline:
            raise ValueError(SLOW)
        return r.status, r.headers, bytes(body)
    except (OSError, http.client.HTTPException):
        raise ValueError(SLOW if time.monotonic() >= deadline else CANNOT)
    finally:
        if late:
            late.cancel()
            cut.close()
        conn.close()
        if raw:
            raw.close()


def _shut(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def fetch(url):
    """The page as text and its content type."""
    deadline = time.monotonic() + MAX_SECONDS
    for _ in range(MAX_REDIRECTS + 1):
        status, headers, body = request(url, deadline)
        if status in (301, 302, 303, 307, 308) and headers.get("Location"):
            url = urllib.parse.urljoin(url, headers["Location"])
            continue
        if status != 200:
            raise ValueError("The page could not be opened (the site answered with an error).")
        if (headers.get("Content-Encoding") or "").lower() == "gzip":
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(body)) as z:
                    body = z.read(MAX_BYTES + 1)
            except (OSError, EOFError):
                raise ValueError(CANNOT)
            if len(body) > MAX_BYTES:
                raise ValueError(BIG)
        kind = headers.get_content_type()
        if kind not in ("text/html", "application/xhtml+xml", "text/plain"):
            raise ValueError("This link is not a web page.")
        charset = headers.get_content_charset()
        if not charset:
            m = re.search(rb"<meta[^>]+charset=[\"']?\s*([\w-]+)", body[:4096], re.I)
            charset = m.group(1).decode() if m else "utf-8"
        try:
            return body.decode(charset, "replace"), kind
        except (LookupError, ValueError):
            return body.decode("utf-8", "replace"), kind
    raise ValueError("Too many redirects.")


# ------------------------------------------------------------ the article inside the page
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
NEVER = {"script", "style", "noscript", "template", "nav", "footer", "aside", "form", "button", "select", "svg", "iframe", "figure", "figcaption", "dialog", "menu"}
JUNK = {"ad", "ads", "advert", "advertisement", "banner", "breadcrumb", "breadcrumbs", "comment", "comments", "cookie", "footer", "menu", "nav", "navbar",
        "navigation", "newsletter", "paywall", "popup", "promo", "recommended", "related", "share", "sharing", "sidebar", "social", "sponsored", "subscribe", "toc", "widget"}
BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "div", "section", "article", "main", "ul", "ol", "table", "tr", "td", "body", "header", "br", "dl", "dt", "dd"}


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, attrs, parent, []


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.at = Node("html", {}, None)
        self.meta_title = self.title = ""
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or "" for k, v in attrs}
        if tag == "meta" and attrs.get("property") == "og:title":
            self.meta_title = attrs.get("content", "")
        if tag in ("p", "li") and self.at.tag == tag:   # closing tags of these are often left out
            self.at, self.depth = self.at.parent, self.depth - 1
        node = Node(tag, attrs, self.at)
        self.at.kids.append(node)
        if tag not in VOID and self.depth < 200:
            self.at, self.depth = node, self.depth + 1

    def handle_endtag(self, tag):
        n, up = self.at, 0
        while n.parent is not None and n.tag != tag:
            n, up = n.parent, up + 1
        if n.parent is not None:
            self.at, self.depth = n.parent, self.depth - up - 1

    def handle_data(self, data):
        if self.at.tag == "title":
            self.title += data
        self.at.kids.append(data)


def junk(node, by_name):
    if node.tag in NEVER or "hidden" in node.attrs or node.attrs.get("aria-hidden") == "true":
        return True
    if node.attrs.get("role") in ("navigation", "banner", "complementary", "contentinfo", "dialog", "menu"):
        return True
    if not by_name or node.tag in ("html", "body", "article", "main"):
        return False
    words = re.split(r"[\s_-]+", (node.attrs.get("class", "") + " " + node.attrs.get("id", "")).lower())
    return bool(JUNK.intersection(words))


def blocks(node, by_name, out, link=False):
    """Appends [text, characters inside links] per block of the page under `node`."""
    if node.tag in BLOCKS:
        out.append(["", 0, node.tag])
    link = link or node.tag == "a"
    for k in node.kids:
        if isinstance(k, str):
            if not out:
                out.append(["", 0, "p"])
            out[-1][0] += k
            out[-1][1] += len(k.strip()) if link else 0
        elif not junk(k, by_name):
            blocks(k, by_name, out, link)
    if node.tag in BLOCKS:
        out.append(["", 0, "p"])


def paragraphs(node, by_name):
    """The text blocks of a node that are not mostly links (menus, lists of other articles)."""
    found, out = [], []
    blocks(node, by_name, found)
    for text, linked, tag in found:
        text = re.sub(r"\s+", " ", text).strip()
        if text and linked < 0.5 * len(text):
            out.append((tag, text))
    return out


def best(root, by_name):
    """The node that holds the article: most sentence-like text directly or one level below."""
    score, nodes = {}, {}

    def walk(node):
        for k in node.kids:
            if isinstance(k, str) or junk(k, by_name):
                continue
            walk(k)
        own = "".join(k if isinstance(k, str) else "" if k.tag not in ("a", "span", "em", "strong", "b", "i", "code", "sup", "sub", "mark", "br")
                      else "".join(x for x in k.kids if isinstance(x, str)) for k in node.kids)
        own = re.sub(r"\s+", " ", own).strip()
        if len(own) < 40:
            return
        linked = sum(len("".join(x for x in k.kids if isinstance(x, str))) for k in node.kids if not isinstance(k, str) and k.tag == "a")
        if linked > len(own) / 2:
            return
        points = 1 + min(len(own) / 100, 5) + own.count(",") + own.count(".")
        up = node.parent if node.tag in ("p", "pre", "blockquote", "li", "span") else node
        for share in (1.0, 0.5, 0.25):
            if up is None:
                break
            score[id(up)] = score.get(id(up), 0) + points * share
            nodes[id(up)] = up
            up = up.parent
    walk(root)
    return nodes[max(score, key=score.get)] if score else root


def extract(page):
    """(title, [paragraphs]) of an HTML page."""
    tree = Tree()
    tree.feed(page)
    tree.close()
    found = []
    for by_name in (True, False):   # a site that names its whole layout "has-sidebar" still gives its text on the second pass
        node = best(tree.root, by_name)
        found = paragraphs(node, by_name)
        if sum(len(t) for _, t in found) >= 200:
            break
    heading = next((t for tag, t in found if tag == "h1"), "")
    if not heading:
        every = []
        blocks(tree.root, False, every)
        heading = next((re.sub(r"\s+", " ", t).strip() for t, _, tag in every if tag == "h1" and t.strip()), "")
    title = re.sub(r"\s+", " ", tree.meta_title or heading or re.split(r"\s+[|–—]\s+", tree.title)[0]).strip()
    return title, [t for tag, t in found if t != title and tag != "h1"]


def article(url):
    """(title, text) of the article at `url`."""
    if "://" not in url:
        url = "https://" + url
    page, kind = fetch(url)
    if kind == "text/plain":
        title, parts = "", [p.strip() for p in re.split(r"\n\s*\n", page) if p.strip()]
    else:
        title, parts = extract(page)
    if sum(len(p) for p in parts) < 200:
        raise ValueError(NO_ARTICLE)
    return title, "\n\n".join(([title] if title else []) + parts)


def run(action, inputs, ctx):
    url = str(inputs.get("url") or "").strip()
    if not url:
        raise ValueError("Paste the link to an article first.")
    if os.environ.get("OV_OFFLINE") == "1":
        raise ValueError(CANNOT)
    ctx.status("Downloading the page")
    title, text = article(url)
    with open(os.path.join(ctx.work_dir, "article.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    short = text
    if len(short) > MAX_TEXT:   # the app shows this much; the file holds everything
        short = short[:MAX_TEXT]
        short = short[:max(short.rfind("\n\n"), MAX_TEXT // 2)]
        ctx.log("The text is long: article.txt holds all of it.")
    return {"outputs": ["article.txt"], "text": short}
