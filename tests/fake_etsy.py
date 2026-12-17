"""
A pretend Etsy shop for testing, with no network and no real shop needed.

FakeEtsy answers the same HTTP requests as Etsy Open API v3 (the endpoints
etsy_bulk.py uses) from data held in memory, and checks the requests the way
Etsy does: the API key, the sign-in token, the shapes of request bodies, and
Etsy's listing rules. Plug it in by replacing `requests.Session` and
`requests.post` (see conftest.py and demo_shop.py).

Where this fake has to guess how Etsy behaves, the guess is marked ASSUMPTION.
When the first real run shows Etsy behaving differently, fix the fake to match,
so the tests keep describing the real API.
"""
import base64
import copy
import hashlib
import json
import re
import threading
import urllib.parse
import urllib.request
import zlib

API = "https://api.etsy.com/v3/application"
TOKEN_URL = "https://api.etsy.com/v3/public/oauth/token"

KEYSTRING = "test-keystring"
SHARED_SECRET = "test-shared-secret"

# Shop setup ids used by the sample shop
READINESS_STANDARD = 9001       # processing profile ("ready to ship in 3-5 days")
SHIPPING_PROFILE = 7001
RETURN_POLICY = 6001
PRINT_PARTNER = 555             # production partner (PrintShrimp)
TAXONOMY_WALL_ART = 2078
SIZE = 100                      # property ids
FRAME = 200

UPDATE_FIELDS = {
    "image_ids", "title", "description", "materials", "should_auto_renew",
    "shipping_profile_id", "return_policy_id", "shop_section_id", "item_weight",
    "item_length", "item_width", "item_height", "item_weight_unit",
    "item_dimensions_unit", "is_taxable", "taxonomy_id", "tags", "who_made",
    "when_made", "featured_rank", "is_personalizable", "personalization_is_required",
    "personalization_char_count_max", "personalization_instructions", "state",
    "is_supply", "production_partner_ids", "type", "is_customizable",
}
CREATE_FIELDS = UPDATE_FIELDS - {"state", "featured_rank"} | {
    "quantity", "price", "readiness_state_id", "styles", "image_ids",
}
WHO_MADE = {"i_did", "someone_else", "collective"}
WHEN_MADE = {"made_to_order", "2010_2019", "2007_2009", "before_2007", "2000_2006", "before_1700", "1700s", "1800s"} | {
    f"19{n}0s" for n in range(10)}   # and 2020_<this year>
CUSTOM_OPTIONS = {513, 514, 516}     # property ids for options the seller names
TAXONOMY = [("Art & Collectibles", 66, [("Prints", 119, [("Digital Prints", 2078, []), ("Giclee", 120, [])]),
                                        ("Photography", 117, [])]),
            ("Home & Living", 891, [("Home Decor", 1000, [("Wall Decor", 1029, [])])])]
STATES = ("active", "inactive", "sold_out", "draft", "expired")


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code = status
        self.text = "" if body is None else json.dumps(body)
        self.content = self.text.encode()

    def json(self):
        return json.loads(self.text)


class Reject(Exception):
    """Raised inside a handler to answer with an Etsy-style error."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _bool(v):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s not in ("true", "false", "1", "0"):
        raise Reject(400, f"Expected a boolean, got '{v}'")
    return s in ("true", "1")


def _int(v, name):
    try:
        return int(v)
    except (TypeError, ValueError):
        raise Reject(400, f"{name} must be an integer")


def _str_list(v):
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [t.strip() for t in str(v or "").split(",") if t.strip()]


def _drawn_photo(listing_id, rank):
    """A simple picture for the pretend shop: hills under a sun, in this listing's colours."""
    hue = listing_id * 47 % 360
    wall = rank > 1  # the second photo is the print on a wall
    art = (f"<rect width='300' height='400' fill='hsl({hue},55%,82%)'/><circle cx='205' cy='130' r='48' fill='hsl({(hue + 40) % 360},85%,62%)'/>"
           f"<path d='M0 270 Q80 190 160 260 T300 230 V400 H0Z' fill='hsl({hue},40%,48%)'/>"
           f"<path d='M0 330 Q110 260 300 330 V400 H0Z' fill='hsl({hue},45%,30%)'/>")
    if wall:
        art = (f"<rect width='300' height='400' fill='#e9e2d8'/><rect y='330' width='300' height='70' fill='#b99a78'/>"
               f"<rect x='78' y='58' width='144' height='194' fill='#222'/><svg x='84' y='64' width='132' height='182' "
               f"viewBox='0 0 300 400' preserveAspectRatio='none'>{art}</svg>")
    return "data:image/svg+xml," + urllib.parse.quote(
        f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 300 400' width='600' height='800'>{art}</svg>")


def _check_title_tags(title=None, tags=None):
    if title is not None:
        if not title.strip():
            raise Reject(400, "Title cannot be empty")
        if len(title) > 140:
            raise Reject(400, "Title must be 140 characters or fewer")
    if tags is not None:
        if len(tags) > 13:
            raise Reject(400, "A listing can have at most 13 tags")
        for t in tags:
            if len(t) > 20:
                raise Reject(400, f"Tag '{t}' is longer than 20 characters")


class FakeEtsy:
    # Shop setup. On the class, so pretend shops saved before these existed have them too.
    shipping_profiles = [{"shipping_profile_id": SHIPPING_PROFILE, "title": "Royal Mail Tracked", "is_deleted": False},
                         {"shipping_profile_id": 7002, "title": "Large prints by courier", "is_deleted": False},
                         {"shipping_profile_id": 7003, "title": "Old profile", "is_deleted": True}]
    processing_profiles = [{"readiness_state_id": READINESS_STANDARD, "readiness_state": "made_to_order",
                            "min_processing_days": 3, "max_processing_days": 5,
                            "processing_days_display_label": "3 - 5 days"}]
    partners = [{"production_partner_id": PRINT_PARTNER, "partner_name": "PrintShrimp", "location": "United Kingdom"}]
    return_policies = [{"return_policy_id": RETURN_POLICY, "accepts_returns": True, "accepts_exchanges": True,
                        "return_deadline": 30}]

    def __init__(self, user_id=84726153, shop_id=31415926, shop_name="TheLeopardsPrints"):
        self.user_id, self.shop_id, self.shop_name = user_id, shop_id, shop_name
        self.listings = {}       # listing_id -> listing, in Etsy's GET format
        self.inventories = {}    # listing_id -> inventory, in Etsy's GET format
        self.sections = {}       # shop_section_id -> title
        self.images = {}         # listing_id -> [{"listing_image_id", "rank", "filename", "size"}]
        self.readiness_ids = {READINESS_STANDARD}
        self.requests = []       # every API request received, in order
        self._faults = []        # errors to return on purpose (see fail_next)
        self._next = 1000000001
        self._token_n = 0
        self._pkce = {}          # state -> code_challenge, from the sign-in link
        self.access_token = self.refresh_token = None
        self.new_tokens()

    # ------------------------------------------------------------------ setup
    def _id(self):
        self._next += 1
        return self._next

    def new_tokens(self, expires_in=3600, with_user_id=True):
        """Issue a fresh access/refresh token pair (old access token stops working)."""
        self._token_n += 1
        prefix = f"{self.user_id}." if with_user_id else ""
        self.access_token = f"{prefix}access-{self._token_n}"
        self.refresh_token = f"refresh-{self._token_n}"
        return {"access_token": self.access_token, "token_type": "Bearer",
                "expires_in": expires_in, "refresh_token": self.refresh_token}

    def revoke_access_token(self):
        """Etsy stops accepting the current access token (the refresh token still works)."""
        self._token_n += 1
        self.access_token = f"{self.user_id}.access-{self._token_n}"

    def add_section(self, title):
        sid = self._id()
        self.sections[sid] = title
        return sid

    def section_id(self, title):
        return next(k for k, v in self.sections.items() if v == title)

    def add_listing(self, title, *, options=None, price=12.00, quantity=10,
                    state="active", listing_type="physical", section=None,
                    tags=("wall art", "art print"), materials=("paper",),
                    description=None, price_on=None, quantity_on=None, sku_on=None,
                    readiness=READINESS_STANDARD, images=2, sku_prefix=None):
        """Add a listing. options: a list of (property_values, price) where
        property_values is a dict like {"Size": "A4"} or {"Size": "A3", "Frame": "Black"}.
        price_on etc. are lists of property names; by default prices vary by every
        property and quantity by none, like most print listings."""
        lid = self._id()
        names = sorted({n for pv, _ in (options or []) for n in pv}, key=["Size", "Frame"].index)
        if price_on is None:
            price_on = names
        quantity_on = quantity_on or []
        sku_on = names if sku_on is None else sku_on
        prop_id = {"Size": SIZE, "Frame": FRAME}
        products = []
        for i, (pv, p) in enumerate(options or [({}, price)]):
            sku = f"{sku_prefix}-{'-'.join(pv.values())}" if sku_prefix and pv else (sku_prefix or "")
            products.append(self._product(
                sku, [{"property_id": prop_id[n], "property_name": n, "scale_id": None,
                       "scale_name": None, "value_ids": [zlib.crc32(f"{n}:{v}".encode()) % 10**8],
                       "values": [v]} for n, v in pv.items()],
                p, 0 if state == "sold_out" else quantity, True,
                readiness if listing_type != "download" else None))
        self.inventories[lid] = {
            "products": products,
            "price_on_property": [prop_id[n] for n in price_on],
            "quantity_on_property": [prop_id[n] for n in quantity_on],
            "sku_on_property": [prop_id[n] for n in sku_on],
            "readiness_state_on_property": [],
        }
        physical = listing_type != "download"
        self.listings[lid] = {
            "listing_id": lid, "user_id": self.user_id, "shop_id": self.shop_id,
            "title": title,
            "description": description or f"{title}.\n\nPrinted on 260gsm archival paper.",
            "state": state, "quantity": 0 if state == "sold_out" else quantity,
            "url": f"https://www.etsy.com/listing/{lid}/{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}",
            "shop_section_id": self.section_id(section) if section else None,
            "tags": list(tags), "materials": list(materials),
            "shipping_profile_id": SHIPPING_PROFILE if physical else None,
            "return_policy_id": RETURN_POLICY,
            "should_auto_renew": True, "listing_type": listing_type,
            "taxonomy_id": TAXONOMY_WALL_ART, "who_made": "i_did",
            "when_made": "2020_2026", "is_supply": False, "is_personalizable": False,
            "personalization_is_required": False, "personalization_char_count_max": None,
            "personalization_instructions": None,
            "production_partner_ids": [PRINT_PARTNER] if physical else [],
            "item_weight": None, "item_weight_unit": None, "item_length": None,
            "item_width": None, "item_height": None, "item_dimensions_unit": None,
            "price": self._money(min(p for _, p in (options or [({}, price)]))),
        }
        self.images[lid] = [{"listing_image_id": self._id(), "rank": r,
                             "filename": f"photo{r}.jpg", "size": 1000} for r in range(1, images + 1)]
        return lid

    def _money(self, amount):
        return {"amount": int(round(amount * 100)), "divisor": 100, "currency_code": "GBP"}

    def _product(self, sku, property_values, price, quantity, enabled, readiness):
        offering = {"offering_id": self._id(), "quantity": quantity,
                    "is_enabled": enabled, "is_deleted": False, "price": self._money(price)}
        if readiness:
            offering["readiness_state_id"] = readiness
        return {"product_id": self._id(), "sku": sku, "is_deleted": False,
                "offerings": [offering], "property_values": property_values}

    def seed_sample_shop(self, extra=0):
        """A small shop that covers every case the tool has to handle. extra adds
        that many more ordinary print listings (e.g. 437 for a 447-listing shop)."""
        animals = self.add_section("Animal Wall Art")
        self.add_section("Botanical Prints")
        self.add_section("Digital Downloads")
        sizes = [({"Size": "A4"}, 12.00), ({"Size": "A3"}, 18.00), ({"Size": "A2"}, 25.00)]
        self.ids = {
            "leopard": self.add_listing(
                "Snow Leopard Japanese Woodblock Wall Art Print", options=sizes,
                section="Animal Wall Art", sku_prefix="LEO",
                tags=["leopard print", "woodblock print", "japandi art"]),
            "fox_one_price": self.add_listing(
                "Fox in Autumn Leaves Art Print", options=[({"Size": "A4"}, 15.00),
                                                           ({"Size": "A3"}, 15.00)],
                price_on=[], section="Animal Wall Art", sku_prefix="FOX"),
            "fern_no_sizes": self.add_listing(
                "Botanical Fern Print", price=9.50, section="Botanical Prints", sku_prefix="FERN"),
            "download": self.add_listing(
                "Printable Leopard Wall Art Digital Download", price=4.50,
                listing_type="download", section="Digital Downloads", quantity=999),
            "framed": self.add_listing(
                "Tiger Framed Wall Art", section="Animal Wall Art", sku_prefix="TIG",
                options=[({"Size": "A4", "Frame": "Unframed"}, 14.00),
                         ({"Size": "A4", "Frame": "Black"}, 29.00),
                         ({"Size": "A3", "Frame": "Unframed"}, 20.00),
                         ({"Size": "A3", "Frame": "Black"}, 39.00)]),
            "unicode": self.add_listing(
                "Café Leopard – Art Déco Print 🐆", options=sizes[:2],
                description='Art Déco leopard, "golden hour" edition.\n\n'
                            "• A4 & A3 sizes\n• £ prices include VAT, commas, too",
                tags=["art déco", "leopard"], section="Animal Wall Art"),
            "draft": self.add_listing("Owl Moon Print", options=sizes[:2], state="draft",
                                      images=0),
            "inactive": self.add_listing("Hare Meadow Print", options=sizes[:2], state="inactive"),
            "expired": self.add_listing("Badger Woodland Print", options=sizes[:2], state="expired"),
            "sold_out": self.add_listing("Heron Lake Print", options=sizes[:2], state="sold_out"),
        }
        for i in range(extra):
            self.add_listing(f"Wildlife Print No. {i + 1:03d}", options=sizes,
                             section="Animal Wall Art", sku_prefix=f"W{i + 1:03d}")
        return animals

    # ----------------------------------------------------------- test helpers
    def fail_next(self, method, path_pattern, status, message="Simulated error", times=1):
        """Make the next `times` matching requests fail with `status`."""
        for _ in range(times):
            self._faults.append((method, re.compile(path_pattern), status, message))

    @property
    def writes(self):
        """The requests that would have changed the shop."""
        return [r for r in self.requests if r["method"] != "GET"]

    def variation(self, listing_id, **props):
        """The product of a listing matching e.g. Size="A3", with price as a float."""
        for p in self.inventories[listing_id]["products"]:
            if {pv["property_name"]: pv["values"][0] for pv in p["property_values"]} == props:
                o = p["offerings"][0]
                return {"sku": p["sku"], "price": o["price"]["amount"] / o["price"]["divisor"],
                        "quantity": o["quantity"], "is_enabled": o["is_enabled"],
                        "readiness_state_id": o.get("readiness_state_id")}
        raise KeyError(props)

    # ----------------------------------------------------------- persistence
    def save(self, path):
        state = {k: v for k, v in self.__dict__.items()
                 if k not in ("requests", "_faults", "_pkce")}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1, ensure_ascii=False, default=list)

    @classmethod
    def load(cls, path):
        fake = cls.__new__(cls)
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        for k in ("listings", "inventories", "sections", "images"):
            state[k] = {int(i): v for i, v in state[k].items()}
        state["readiness_ids"] = set(state["readiness_ids"])
        fake.__dict__.update(state)
        fake.requests, fake._faults, fake._pkce = [], [], {}
        return fake

    # ------------------------------------------------------------- sign-in
    def approve_in_browser(self, url):
        """Stand-in for webbrowser.open on Etsy's consent page: checks the link and
        'clicks Allow access', which sends the browser to the tool's redirect URI."""
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        assert q["client_id"] == KEYSTRING and q["response_type"] == "code"
        assert q["code_challenge_method"] == "S256"
        self._pkce[q["state"]] = q["code_challenge"]
        target = q["redirect_uri"] + "?" + urllib.parse.urlencode(
            {"code": "auth-code-" + q["state"], "state": q["state"]})
        threading.Thread(target=lambda: urllib.request.urlopen(target, timeout=5).read(),
                         daemon=True).start()
        return True

    def token_post(self, url, data=None, **kw):
        """Stand-in for requests.post to Etsy's token URL."""
        if url != TOKEN_URL:
            return FakeResponse(404, {"error": "not found"})
        data = data or {}
        if data.get("client_id") != KEYSTRING:
            return FakeResponse(401, {"error": "invalid_client"})
        if data.get("grant_type") == "refresh_token":
            if data.get("refresh_token") != self.refresh_token:
                return FakeResponse(400, {"error": "invalid_grant"})
            # ASSUMPTION: Etsy's auth docs say the "<user_id>." prefix comes with the
            # authorization-code grant, so refreshed tokens here go without it.
            return FakeResponse(200, self.new_tokens(with_user_id=False))
        if data.get("grant_type") == "authorization_code":
            state = str(data.get("code", "")).replace("auth-code-", "", 1)
            challenge = self._pkce.pop(state, None)
            verifier = data.get("code_verifier", "")
            expect = base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            if not challenge or challenge != expect:
                return FakeResponse(400, {"error": "invalid_grant",
                                          "error_description": "code_verifier is invalid"})
            return FakeResponse(200, self.new_tokens())
        return FakeResponse(400, {"error": "unsupported_grant_type"})

    # --------------------------------------------------------------- HTTP
    def request(self, method, url, headers=None, timeout=None, params=None,
                data=None, json=None, files=None):
        """Stand-in for requests.Session().request."""
        assert url.startswith(API), f"request outside the Etsy API: {url}"
        path = urllib.parse.urlparse(url).path[len("/v3/application"):]
        uploaded = {}
        for name, f in (files or {}).items():
            fname, fh = f[0], f[1]
            uploaded[name] = (fname, fh.read())
        self.requests.append({"method": method, "path": path, "params": params,
                              "data": copy.deepcopy(data), "json": copy.deepcopy(json),
                              "files": {k: (n, len(b)) for k, (n, b) in uploaded.items()}})
        headers = headers or {}
        if headers.get("x-api-key") != f"{KEYSTRING}:{SHARED_SECRET}":
            return FakeResponse(403, {"error": "Invalid API key: should be keystring:shared_secret"})
        if headers.get("Authorization") != f"Bearer {self.access_token}":
            return FakeResponse(401, {"error": "invalid_token"})
        for i, (m, pat, status, message) in enumerate(self._faults):
            if m == method and pat.fullmatch(path):
                del self._faults[i]
                return FakeResponse(status, {"error": message})
        try:
            for m, pattern, handler in self._routes():
                match = re.fullmatch(pattern, path)
                if m == method and match:
                    status, body = handler(*map(int, match.groups()), params=params or {},
                                           data=data or {}, json=json, files=uploaded)
                    return FakeResponse(status, body)
        except Reject as r:
            return FakeResponse(r.status, {"error": str(r)})
        return FakeResponse(404, {"error": f"No such endpoint: {method} {path}"})

    def _routes(self):
        return [
            ("GET", r"/users/(\d+)/shops", self._get_shop),
            ("GET", r"/shops/(\d+)/listings", self._list_listings),
            ("POST", r"/shops/(\d+)/listings", self._create_listing),
            ("PATCH", r"/shops/(\d+)/listings/(\d+)", self._update_listing),
            ("POST", r"/shops/(\d+)/listings/(\d+)/images", self._upload_image),
            ("GET", r"/shops/(\d+)/sections", self._get_sections),
            ("GET", r"/shops/(\d+)/shipping-profiles", self._shop_list("shipping_profiles")),
            ("GET", r"/shops/(\d+)/readiness-state-definitions", self._shop_list("processing_profiles")),
            ("GET", r"/shops/(\d+)/production-partners", self._shop_list("partners")),
            ("GET", r"/shops/(\d+)/policies/return", self._shop_list("return_policies")),
            ("GET", r"/seller-taxonomy/nodes", self._get_categories),
            ("GET", r"/listings/(\d+)/images", self._get_images),
            ("GET", r"/listings/(\d+)", self._get_listing),
            ("DELETE", r"/listings/(\d+)", self._delete_listing),
            ("GET", r"/listings/(\d+)/inventory", self._get_inventory),
            ("PUT", r"/listings/(\d+)/inventory", self._put_inventory),
        ]

    def _my_shop(self, shop_id):
        if shop_id != self.shop_id:
            raise Reject(403, "You don't have access to this shop")

    def _listing(self, listing_id):
        if listing_id not in self.listings:
            raise Reject(404, f"Listing {listing_id} not found")
        return self.listings[listing_id]

    def _get_shop(self, user_id, **kw):
        if user_id != self.user_id:
            raise Reject(403, "You can only look up your own shop")
        return 200, {"shop_id": self.shop_id, "shop_name": self.shop_name,
                     "user_id": self.user_id, "currency_code": "GBP"}

    def _list_listings(self, shop_id, params, **kw):
        self._my_shop(shop_id)
        state = params.get("state", "active")
        if state not in STATES:
            raise Reject(400, f"Invalid state '{state}'")
        limit, offset = _int(params.get("limit", 25), "limit"), _int(params.get("offset", 0), "offset")
        if not 1 <= limit <= 100:
            raise Reject(400, "limit must be between 1 and 100")
        matches = [l for _, l in sorted(self.listings.items()) if l["state"] == state]
        return 200, {"count": len(matches),
                     "results": [self._out(l) for l in matches[offset:offset + limit]]}

    def _get_sections(self, shop_id, **kw):
        self._my_shop(shop_id)
        res = [{"shop_section_id": k, "title": v, "rank": i, "user_id": self.user_id,
                "active_listing_count": sum(1 for l in self.listings.values()
                                            if l["shop_section_id"] == k and l["state"] == "active")}
               for i, (k, v) in enumerate(self.sections.items(), 1)]
        return 200, {"count": len(res), "results": res}

    def _shop_list(self, what):
        def answer(shop_id, **kw):
            self._my_shop(shop_id)
            return 200, {"count": len(getattr(self, what)), "results": copy.deepcopy(getattr(self, what))}
        return answer

    def _get_categories(self, **kw):
        def nodes(tree, level=0, above=None):
            return [{"id": i, "level": level, "name": name, "parent_id": above,
                     "children": nodes(kids, level + 1, i)} for name, i, kids in tree]
        return 200, {"count": len(TAXONOMY), "results": nodes(TAXONOMY)}

    def _get_images(self, listing_id, **kw):
        self._listing(listing_id)
        out = []
        for i in self.images[listing_id]:
            # The real ones are on https://i.etsystatic.com. These are drawn here, or are
            # the uploads the desktop interface keeps (see _uploaded_photo in etsy_web.py).
            url = "/photos/" + urllib.parse.quote(i["filename"])
            if re.fullmatch(r"photo\d+\.jpg", i["filename"]) and i["size"] == 1000:
                url = _drawn_photo(listing_id, i["rank"])
            out.append({"listing_id": listing_id, "listing_image_id": i["listing_image_id"], "rank": i["rank"],
                        "alt_text": None, **{k: url for k in ("url_75x75", "url_170x135", "url_570xN", "url_fullxfull")}})
        return 200, {"count": len(out), "results": out}

    @staticmethod
    def _out(listing):
        """Etsy takes production_partner_ids, but answers with production_partners."""
        out = copy.deepcopy(listing)
        out["production_partners"] = [p for p in copy.deepcopy(FakeEtsy.partners)
                                      if p["production_partner_id"] in out.pop("production_partner_ids", [])]
        return out

    def _get_listing(self, listing_id, **kw):
        return 200, self._out(self._listing(listing_id))

    def _get_inventory(self, listing_id, **kw):
        self._listing(listing_id)
        return 200, copy.deepcopy(self.inventories[listing_id])

    def _delete_listing(self, listing_id, **kw):
        self._listing(listing_id)
        for d in (self.listings, self.inventories, self.images):
            d.pop(listing_id, None)
        return 204, None

    def _upload_image(self, shop_id, listing_id, files, data, **kw):
        self._my_shop(shop_id)
        self._listing(listing_id)
        if "image" not in files:
            raise Reject(400, "Missing image file")
        fname, content = files["image"]
        if not content:
            raise Reject(400, "The image file is empty")
        if len(self.images[listing_id]) >= 20:
            raise Reject(400, "A listing can have at most 20 images")
        rank = _int(data.get("rank", len(self.images[listing_id]) + 1), "rank")
        img = {"listing_image_id": self._id(), "rank": rank, "filename": fname,
               "size": len(content)}
        self.images[listing_id].append(img)
        return 201, {"listing_id": listing_id, **img}

    def _apply_fields(self, listing, data, allowed):
        unknown = set(data) - allowed
        if unknown:
            raise Reject(400, f"Unknown parameter(s): {', '.join(sorted(unknown))}")
        for k, v in data.items():
            if k in ("tags", "materials"):
                listing[k] = _str_list(v)
            elif k == "production_partner_ids":
                listing[k] = [int(x) for x in _str_list(v)]
            elif k in ("should_auto_renew", "is_supply", "is_personalizable",
                       "personalization_is_required", "is_taxable", "is_customizable"):
                listing[k] = _bool(v)
            elif k == "shop_section_id":
                sid = _int(v, k)
                if sid and sid not in self.sections:
                    raise Reject(400, f"Shop section {sid} doesn't exist")
                listing[k] = sid or None   # ASSUMPTION: 0 removes the section
            elif k in ("shipping_profile_id", "return_policy_id", "taxonomy_id",
                       "readiness_state_id"):
                listing[k] = _int(v, k)
            elif k == "who_made":
                if v not in WHO_MADE:
                    raise Reject(400, f"Invalid who_made '{v}'")
                listing[k] = v
            elif k == "when_made":
                if v not in WHEN_MADE and not re.fullmatch(r"2020_20\d\d", str(v)):
                    raise Reject(400, f"Invalid when_made '{v}'")
                listing[k] = v
            elif k == "type":
                if v not in ("physical", "download", "both"):
                    raise Reject(400, f"Invalid type '{v}'")
                listing["listing_type"] = v
            else:
                listing[k] = v
        _check_title_tags(listing.get("title"), listing.get("tags"))

    def _update_listing(self, shop_id, listing_id, data, json=None, **kw):
        self._my_shop(shop_id)
        if json is not None:
            raise Reject(400, "updateListing expects form fields, not a JSON body")
        listing = copy.deepcopy(self._listing(listing_id))
        if "state" in data:
            new = data["state"]
            if new not in ("active", "inactive"):
                raise Reject(400, "state can only be set to active or inactive")
            # ASSUMPTION: Etsy won't publish a listing that has no photos
            if new == "active" and not self.images.get(listing_id):
                raise Reject(400, "A listing needs at least one image before it can be active")
        self._apply_fields(listing, data, UPDATE_FIELDS)
        self.listings[listing_id] = listing
        return 200, self._out(listing)

    def _create_listing(self, shop_id, data, json=None, **kw):
        self._my_shop(shop_id)
        if json is not None:
            raise Reject(400, "createDraftListing expects form fields, not a JSON body")
        for k in ("quantity", "title", "description", "price", "who_made", "when_made",
                  "taxonomy_id"):
            if data.get(k) in (None, ""):
                raise Reject(400, f"Missing required parameter: {k}")
        ltype = data.get("type", "physical")
        if ltype != "download":
            if not data.get("readiness_state_id"):
                raise Reject(400, "readiness_state_id is required for physical listings")
            if _int(data["readiness_state_id"], "readiness_state_id") not in self.readiness_ids:
                raise Reject(400, "readiness_state_id doesn't belong to this shop")
            if not data.get("shipping_profile_id"):
                raise Reject(400, "shipping_profile_id is required for physical listings")
        price = float(data["price"])
        quantity = _int(data["quantity"], "quantity")
        if price < 0.20:
            raise Reject(400, "Price must be at least 0.20")
        if not 1 <= quantity <= 999:
            raise Reject(400, "Quantity must be between 1 and 999")
        lid = self._id()
        listing = {
            "listing_id": lid, "user_id": self.user_id, "shop_id": self.shop_id,
            "state": "draft", "quantity": quantity, "listing_type": "physical",
            "url": f"https://www.etsy.com/listing/{lid}", "shop_section_id": None,
            "tags": [], "materials": [], "shipping_profile_id": None,
            "return_policy_id": None, "should_auto_renew": False, "is_supply": False,
            "production_partner_ids": [], "price": self._money(price),
        }
        fields = {k: v for k, v in data.items() if k not in ("quantity", "price", "readiness_state_id")}
        self._apply_fields(listing, fields, CREATE_FIELDS)
        rs = _int(data["readiness_state_id"], "readiness_state_id") if data.get("readiness_state_id") else None
        self.listings[lid] = listing
        self.inventories[lid] = {
            "products": [self._product("", [], price, quantity, True, rs)],
            "price_on_property": [], "quantity_on_property": [], "sku_on_property": [],
            "readiness_state_on_property": [],
        }
        self.images[lid] = []
        return 201, self._out(listing)

    def _put_inventory(self, listing_id, json=None, data=None, **kw):
        listing = self._listing(listing_id)
        if json is None:
            raise Reject(400, "updateListingInventory expects a JSON body")
        products = json.get("products")
        if not isinstance(products, list) or not products:
            raise Reject(400, "products must be a non-empty list")
        physical = listing["listing_type"] != "download"
        stored = []
        for p in products:
            offerings = p.get("offerings")
            if not isinstance(offerings, list) or len(offerings) != 1:
                raise Reject(400, "Each product needs exactly one offering")
            o = offerings[0]
            if not isinstance(o.get("price"), (int, float)) or isinstance(o.get("price"), bool):
                raise Reject(400, "offering price must be a number (e.g. 12.5), "
                                  f"got {type(o.get('price')).__name__}")
            if o["price"] < 0.20:
                raise Reject(400, "Price must be at least 0.20")
            if not isinstance(o.get("quantity"), int) or not 0 <= o["quantity"] <= 999:
                raise Reject(400, "quantity must be a whole number from 0 to 999")
            if not isinstance(o.get("is_enabled"), bool):
                raise Reject(400, "is_enabled must be true or false")
            rs = o.get("readiness_state_id")
            if physical and rs not in self.readiness_ids:
                raise Reject(400, "readiness_state_id is required on every offering "
                                  "of a physical listing")
            pvs = []
            for pv in p.get("property_values", []):
                if "property_id" not in pv or not pv.get("values"):
                    raise Reject(400, "property_values need a property_id and values")
                if any(c in v for v in pv["values"] for c in "()"):
                    raise Reject(400, "property values can't contain parentheses")
                if pv["property_id"] in CUSTOM_OPTIONS and not pv.get("property_name"):
                    raise Reject(400, "a custom property needs a property_name")
                pvs.append({"property_id": pv["property_id"],
                            "property_name": pv.get("property_name"),
                            "scale_id": pv.get("scale_id"), "scale_name": None,
                            "value_ids": pv.get("value_ids", []), "values": pv["values"]})
            stored.append(self._product(p.get("sku") or "", pvs, o["price"], o["quantity"],
                                        o["is_enabled"], rs))
        used_props = {pv["property_id"] for p in stored for pv in p["property_values"]}
        on = {}
        for field in ("price", "quantity", "sku", "readiness_state"):
            ids = json.get(f"{field}_on_property", [])
            if any(i not in used_props for i in ids):
                raise Reject(400, f"{field}_on_property names a property the products don't have")
            on[field] = ids
            groups = {}
            for p in stored:
                key = tuple((pv["property_id"], tuple(pv["values"]))
                            for pv in p["property_values"] if pv["property_id"] in ids)
                o = p["offerings"][0]
                val = {"price": o["price"]["amount"], "quantity": o["quantity"],
                       "sku": p["sku"], "readiness_state": o.get("readiness_state_id")}[field]
                groups.setdefault(key, set()).add(val)
            if any(len(v) > 1 for v in groups.values()):
                raise Reject(400, f"Products have different {field} values but "
                                  f"{field}_on_property doesn't allow that")
        self.inventories[listing_id] = {
            "products": stored, "price_on_property": on["price"],
            "quantity_on_property": on["quantity"], "sku_on_property": on["sku"],
            "readiness_state_on_property": on["readiness_state"],
        }
        return 200, copy.deepcopy(self.inventories[listing_id])
