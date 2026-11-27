"""Your cart. Complete every TODO until `python manage.py test` is green.

The rules (money, stock, coupons, checkout) are in README.md and in shop/domain.py. Do not change
shop/domain.py or the tests. Money is Decimal (never float) and the price always comes from the
catalog, never from the request.
"""
from decimal import Decimal  # noqa: F401

from shop.domain import (  # noqa: F401  (you will need most of these)
    COUPONS,
    IGV_RATE,
    CartError,
    InvalidCoupon,
    InvalidQuantity,
    Line,
    OutOfStock,
    UnknownProduct,
    fmt,
    money,
)


def _check_qty(qty):
    """A quantity is a real int (not bool, float or str) of 1 or more."""
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        raise InvalidQuantity(f"Cantidad no válida: {qty!r}")


class Cart:
    def __init__(self, catalog):
        self._catalog = catalog  # sku -> Product (price Decimal, stock int)
        self._qty = {}  # sku -> quantity, in insertion order
        self._coupon = None  # one coupon per cart

    # --- persistence between requests (already done) ---
    def to_state(self):
        return {"qty": dict(self._qty), "coupon": self._coupon}

    @classmethod
    def from_state(cls, catalog, state):
        cart = cls(catalog)
        cart._qty = {sku: int(q) for sku, q in state.get("qty", {}).items() if sku in catalog}
        cart._coupon = state.get("coupon")
        return cart

    # --- lines ---
    def add(self, sku, qty=1):
        """qty is an int >= 1 (InvalidQuantity); the sku exists (UnknownProduct); what is already in
        the cart plus qty must not exceed the stock (OutOfStock, cart unchanged)."""
        _check_qty(qty)
        product = self._catalog.get(sku)
        if product is None:
            raise UnknownProduct(f"No existe el producto {sku!r}")
        wanted = self.qty_of(sku) + qty
        if wanted > product.stock:
            raise OutOfStock(f"{sku}: tendrías {wanted} en el carrito y quedan {product.stock}")
        self._qty[sku] = wanted



    def remove(self, sku, qty=None):
        """qty=None removes the whole line; otherwise subtract qty and drop the line when it reaches
        zero (removing more than there is also drops it). Never leaves a negative quantity."""
        if sku not in self._qty:
            raise UnknownProduct(f"{sku!r} no está en el carrito")
        if qty is not None:
            _check_qty(qty)
            left = self._qty[sku] - qty
            if left > 0:
                self._qty[sku] = left
                return
        del self._qty[sku]


    def qty_of(self, sku):
        return self._qty.get(sku, 0)

    def lines(self):
        """One Line(sku, name, unit_price, qty) per sku, in insertion order, price from the catalog."""
        return [
            Line(sku, self._catalog[sku].name, self._catalog[sku].price, qty)
            for sku, qty in self._qty.items()
        ]


    # --- coupon and totals ---
    def apply_coupon(self, code):
        """Code without spaces and in upper case; unknown -> InvalidCoupon (the cart keeps its coupon).
        One coupon per cart: applying again (the same or another) REPLACES it, never adds up."""
        normalized = code.strip().upper() if isinstance(code, str) else None
        if normalized not in COUPONS:
            raise InvalidCoupon(f"Cupón desconocido: {code!r}")
        self._coupon = normalized



    def subtotal(self):
        """Sum of price * qty, rounded to cents (Decimal)."""
        return money(sum((line.total for line in self.lines()), Decimal("0")))


    def discount(self):
        """Percent coupon = subtotal * pct / 100 rounded half up; fixed coupon = the amount, but never
        more than the subtotal; no coupon = Decimal('0.00')."""
        if self._coupon is None:
            return money(Decimal("0"))
        kind, amount = COUPONS[self._coupon]
        subtotal = self.subtotal()
        if kind == "percent":
            return money(subtotal * amount / 100)
        return money(min(amount, subtotal))


    def igv(self):
        """18 % of (subtotal - discount), rounded half up."""
        return money((self.subtotal() - self.discount()) * IGV_RATE)


    def total(self):
        """(subtotal - discount) + igv: the sum of the parts already rounded."""
        return money(self.subtotal() - self.discount()) + self.igv()


    def summary(self):
        """The dict the API returns: lines, coupon and the four totals, money as 2-decimal strings."""
        return {
            "lines": [
                {"sku": line.sku, "name": line.name, "unit_price": fmt(line.unit_price), "qty": line.qty,
                 "line_total": fmt(line.total)}
                for line in self.lines()
            ],
            "coupon": self._coupon,
            "subtotal": fmt(self.subtotal()),
            "discount": fmt(self.discount()),
            "igv": fmt(self.igv()),
            "total": fmt(self.total()),
        }


    # --- checkout ---
    def checkout(self):
        """Empty cart -> CartError. The stock of EVERY line is checked again before any is lowered
        (OutOfStock, nothing changes); then the stock goes down, the cart is emptied and the order
        summary is returned."""
        if not self._qty:
            raise CartError("El carrito está vacío")
        for sku, qty in self._qty.items():
            stock = self._catalog[sku].stock
            if qty > stock:
                raise OutOfStock(f"{sku}: pides {qty} y ahora quedan {stock}")
        order = self.summary()
        for sku, qty in self._qty.items():
            self._catalog[sku].stock -= qty
        self._qty = {}
        self._coupon = None
        return order



def add_from_payload(cart, payload):
    """Translate the JSON body of POST /api/cart/items/ ({"sku": ..., "qty": ...}) into cart.add.

    The body is untrusted: if it is not a dict with a string «sku», raise CartError. Only «sku» and
    «qty» are read; any «price» (or other key) is ignored: the catalog is the only source of prices.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("sku"), str):
        raise CartError("El cuerpo debe ser un objeto con el campo «sku» de texto")
    cart.add(payload["sku"], payload.get("qty", 1))
