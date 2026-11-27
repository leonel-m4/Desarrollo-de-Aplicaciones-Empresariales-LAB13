# Entregable LAB13 – El carrito revisado por pruebas

Nov 27, 2026 · @Leonel Retamozo

## Pasos 1 y 2 — Puesta en marcha y lectura del código

Mi carrito terminó con las 67 pruebas en verde, y el de la IA pasó de 18 pruebas fallidas a 0 con cinco arreglos, cada uno en su propio commit. Repositorio: `leonel-m4/Desarrollo-de-Aplicaciones-Empresariales-LAB13`, rama `main`.

### Paso 1. Entorno y reglas de la tienda

Comandos ejecutados: `python -m venv`, `pip install -r requirements.txt` (Django 5.2.19), `python manage.py migrate`, `python manage.py seed_shop` → «Catálogo cargado: 8 productos.»

Repetido el 27 de noviembre en mi Windows (Python 3.14) con `.venv`: `pip install -r requirements.txt` instaló Django 6.1.3, que cabe en `Django>=5.2,<7`; `migrate` → «No migrations to apply»; `seed_shop` → «Catálogo cargado: 8 productos.». Con el carrito ya terminado, `python manage.py test` da 67/67 OK en los modos `team` y `ai`, y `gate` sale con código 0 en los dos. En la consola de Windows, `gate` necesita `$env:PYTHONUTF8 = "1"`: si no, se cae con `UnicodeDecodeError` al leer los acentos de la salida de las pruebas.

| Regla | Con mis palabras |
| --- | --- |
| Dinero | Todo importe es `Decimal`. Se redondea al céntimo y la mitad sube: 0,845 pasa a 0,85. Un `float` no sirve porque no guarda los céntimos exactos. |
| Precio | El precio lo pone siempre el catálogo del servidor. Si la petición trae un precio, se ignora. |
| Cantidad | Solo enteros desde 1. Si se quita más de lo que hay, la línea desaparece; nunca queda una cantidad negativa. |
| Existencias | Lo que ya está en el carrito más lo nuevo no puede superar las existencias. Al pagar se vuelve a comprobar y las existencias nunca bajan de cero. |
| Cupón | Un solo cupón por carrito. BIENVENIDA10 quita el 10 % del subtotal y MENOS20 quita S/ 20 sin pasar del subtotal. Aplicar otro cupón, o el mismo, lo reemplaza: nunca se suman. |
| Totales | Subtotal = Σ precio × cantidad. IGV = 18 % de (subtotal − descuento). Total = (subtotal − descuento) + IGV, con cada parte ya redondeada. |

Primera ejecución de `python manage.py test`:

```
Ran 67 tests in 0.351s
FAILED (failures=2, errors=67)
```

(Los «errors» suman más de 67 porque cada subTest cuenta por separado.) Las pruebas que ya pasan son las 7 de la auditoría (`test_audit`): un carrito coherente, cupón doble, redondeo con float, existencias, cantidad negativa, precio del cliente y la salida JSON. Pasan porque `shop/audit.py` no usa nuestro carrito: recalcula los totales con `reference_totals` de `shop/domain.py` y compara el JSON declarado contra el catálogo. Las 2 de auditoría que fallan son las de `--replay`, que sí reconstruyen el carrito con la implementación activa y reciben `REPLAY_UNAVAILABLE` (NotImplementedError).

### Paso 2. domain.py, cart\_team.py e impl.py

**Catálogo de datos puros.** El carrito recibe un diccionario `sku → Product`, donde `Product` es un dataclass, y no usa el modelo de Django. Así la lógica se prueba sin base de datos ni HTTP: las pruebas usan `catalog_data()`, que siempre da el mismo catálogo, y la misma clase sirve para la API (`catalog_from_db`), para la auditoría y para la compuerta. La capa de Django solo traduce: lee el catálogo de la base y, después del pago, guarda las existencias con `save_stock`.

**`_qty` y el precio.** `_qty` guarda solo `sku → cantidad`, en el orden en que se agregaron. El precio no se guarda en el carrito: `lines()` lo lee del catálogo cada vez. Si se guardara, el carrito (que vive en la sesión, `to_state`) podría quedarse con un precio viejo o con uno que mandó el cliente, y el catálogo dejaría de ser la única fuente del precio.

**`shop/impl.py` y `SHOP_MODE`.** Lee la variable de entorno `SHOP_MODE` (por defecto `team`) e importa el módulo que corresponde: `team` → `shop.cart_team`, `ai` → `shop.cart_ai`, `solutions` → `teacher.solutions.cart`. Con un modo inválido o un módulo que no existe lanza `RuntimeError`. Las pruebas, la API y la auditoría usan `impl.cart`, así que la misma batería juzga cualquier carrito.

## Pasos 3 y 4 — Líneas, existencias y pago

### Paso 3. add, remove, lines y validación (commit `f0ea96d`)

- `_check_qty` acepta solo `int` ≥ 1 y rechaza `bool`, `float`, `str` y `None` con `InvalidQuantity`. Hace falta descartar `bool` aparte porque en Python `True` es un `int`.
- `add` valida la cantidad, que el SKU exista (`UnknownProduct`) y las existencias, y suma a la línea si ya estaba.
- `remove` sin `qty` borra la línea. Con `qty` resta, y si quedan 0 o menos borra la línea. Un SKU que no está en el carrito da `UnknownProduct`.
- `lines` arma `Line(sku, name, unit_price, qty)` con el precio del catálogo, en orden de inserción.

`python manage.py test shop.tests.test_lines` en ese commit: 15 pruebas, 12 en verde. Las otras 3 (`test_new_cart_is_empty`, `test_remove_more_than_there_is…` y `test_state_survives…`) llaman a `total()`, `apply_coupon` y `summary()`, que se escriben en los pasos 6 y 7. Desde el paso 7: **Ran 15 tests — OK**.

**Por qué `remove` borra la línea al llegar a cero.** Una línea con cantidad 0 no es una compra: aparecería en el resumen con total 0 y seguiría contando como «ya en el carrito». Si se permitiera una cantidad negativa, `precio × cantidad` restaría del subtotal: con 1 teclado (189,00) y −3 mouses (−119,70) el subtotal sería 69,30. El cliente se llevaría el teclado con un descuento que nadie autorizó, y al pagar las existencias del mouse subirían en vez de bajar. Es justo lo que declara `carts/04-cantidad-negativa.json`.

### Paso 4. add acumulativo y checkout (commit `e715b3d`)

- `add` compara `qty_of(sku) + qty` con las existencias, no solo `qty`.
- `checkout` falla con `CartError` si el carrito está vacío. Primero recorre **todas** las líneas comprobando las existencias, sin tocar nada. Solo si todas alcanzan, arma el resumen, baja las existencias del catálogo y vacía el carrito y el cupón.

`python manage.py test shop.tests.test_stock`: 10 pruebas, 7 en verde en ese commit. Las otras 3 necesitaban `summary()` (paso 6) y `apply_coupon` (paso 7). Desde el paso 7: **Ran 10 tests — OK**.

**Por qué el pago vuelve a comprobar las existencias.** `add` comprobó las existencias en el momento de agregar, pero el carrito vive en la sesión y entre agregar y pagar pueden pasar minutos. En ese tiempo otro cliente pudo comprar las mismas unidades (`test_checkout_checks_the_stock_again` lo simula bajando el mousepad de 2 a 1). Sin la segunda comprobación, las existencias quedarían en −1, es decir, se vendería algo que no hay. Se comprueba todo antes de restar nada para que un pago rechazado no deje las existencias a medio descontar.

**Dos clientes que pagan las últimas unidades a la vez.** Ambos leen «quedan 2», los dos pasan la comprobación y los dos restan 2. Si el segundo guarda después, gana su escritura (`save_stock` escribe un valor absoluto) y se venden 4 unidades de 2. Con cálculos que dieran −2, el `CHECK` del `PositiveIntegerField` rechazaría la escritura (última defensa). La vista usa `transaction.atomic()`, pero `catalog_from_db()` no bloquea las filas. En una tienda real haría falta `select_for_update()` o una actualización condicional (`UPDATE … SET stock = stock - n WHERE stock >= n`) para que el segundo pago reciba un 409.

## Pasos 5 y 6 — Dinero con Decimal

### Paso 5. float contra Decimal

```
>>> 0.1 + 0.2
0.30000000000000004
>>> Decimal("0.1") + Decimal("0.2")
Decimal('0.3')
>>> round(0.845, 2)
0.84
>>> Decimal("0.845").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
Decimal('0.85')
>>> Decimal(0.845)   # lo que de verdad guarda el float
Decimal('0.8449999999999999733546474089962430298328399658203125')
```

Un `float` guarda el número en binario (mantisa de 53 bits). 0,845 = 169/200, y 200 tiene el factor 5, así que en base 2 la fracción es infinita y periódica. Se guarda el binario más cercano, 0,84499999…, que queda justo por debajo de la mitad, y por eso `round` da 0,84. `Decimal("0.845")` guarda exactamente los dígitos decimales. La tienda redondea al céntimo **hacia arriba en la mitad** (`ROUND_HALF_UP`, helper `money`): 0,845 → 0,85 y 0,005 → 0,01.

### Paso 6. subtotal, discount, igv, total y summary (commit `58ecac9`)

- `subtotal` = `money(Σ line.total)` con `Decimal("0")` como valor inicial, para que la suma nunca sea `int` ni `float`.
- `discount`: sin cupón da `0.00`. Con un cupón de porcentaje, `money(subtotal × pct / 100)`. Con uno fijo, `money(min(monto, subtotal))`.
- `igv` = `money((subtotal − descuento) × IGV_RATE)`, y `total` = `money(subtotal − descuento) + igv`: la suma de las partes ya redondeadas.
- `summary` devuelve los importes como cadenas de dos decimales con `fmt`.

`python manage.py test shop.tests.test_totals`: 6 de 10 en verde en ese commit. Las otras 4 aplican un cupón (paso 7). Desde el paso 7: **Ran 10 tests — OK**.

**Cálculo a mano: 1 mousepad (S/ 8,45) con BIENVENIDA10**

| Concepto | Cálculo | Resultado |
| --- | --- | --- |
| Subtotal | 8,45 × 1 | 8,45 |
| Descuento | 8,45 × 10 % = 0,845 → mitad hacia arriba | 0,85 |
| Base | 8,45 − 0,85 | 7,60 |
| IGV | 7,60 × 18 % = 1,368 | 1,37 |
| Total | 7,60 + 1,37 | 8,97 |

Coincide con `test_the_discount_rounds_half_up` (descuento `0.85`, total `8.97`). El carrito de la IA, con `float`, daba un descuento de 0,84.

## Pasos 7 a 9 — Cupones, API y prueba completa

### Paso 7. apply\_coupon (commit `9a24718`)

El código se normaliza con `strip().upper()`. Si no es un `str` o no está en `COUPONS`, se lanza `InvalidCoupon` y el cupón anterior no cambia. Se guarda en `self._coupon` (uno solo), así que aplicar otro, o el mismo, reemplaza al anterior. El tope del cupón fijo está en `discount()` con `min(monto, subtotal)`. `python manage.py test shop.tests.test_coupons`: **Ran 9 tests — OK**. Con esto también quedan en verde `test_lines`, `test_stock` y `test_totals`.

**Doble clic en «Aplicar cupón».** El navegador manda dos `POST /api/cart/coupon/` iguales. Si el carrito acumulara (como el de la IA, que hacía `append` a una lista), el segundo clic aplicaría otro 10 %: con el teclado, 37,80 de descuento en vez de 18,90. Lo mismo pasa con un reintento automático de red. La tienda no debe acumular porque la regla es un cupón por carrito y porque la operación tiene que ser **idempotente**: repetirla debe dar el mismo resultado que hacerla una vez. Reemplazar en vez de sumar lo garantiza sin depender de que el cliente se porte bien.

### Paso 8. add\_from\_payload (commit `51650a6`)

Rechaza con `CartError` (HTTP 400) un cuerpo que no sea `dict` o que no tenga un `sku` de texto, y llama a `cart.add(payload["sku"], payload.get("qty", 1))`. Nunca lee `price`. `python manage.py test shop.tests.test_api`: **Ran 14 tests — OK**.

**Por qué el precio no puede venir del cliente.** El cliente controla todo lo que envía: cualquiera puede cambiar el JSON con las herramientas del navegador, curl o Postman. Si el servidor aceptara `price`, alguien se llevaría una laptop de 2499,90 por 0,01 (`carts/02-precio-del-cliente.json`) o, con `"price": -100`, generaría un subtotal negativo, es decir, un «reembolso». Es un fallo de seguridad: manipular los parámetros para cambiar el precio. Por eso el precio sale solo del catálogo del servidor.

(Commit `b087e5e`: solo formato PEP 8 en `cart_team.py`.)

### Paso 9. API a mano y prueba completa

Servidor con `python manage.py runserver` (catálogo recién cargado con `seed_shop`). Las cookies guardan la sesión, que es donde vive el carrito. En Windows sirve igual con `curl.exe`.

```
$ curl -s -c cookies.txt -b cookies.txt -X POST http://127.0.0.1:8000/api/cart/items/ -H "Content-Type: application/json" -d '{"sku": "MOU-01", "qty": 2}'
{"lines": [{"sku": "MOU-01", "name": "Mouse inalámbrico", "unit_price": "39.90", "qty": 2, "line_total": "79.80"}], "coupon": null, "subtotal": "79.80", "discount": "0.00", "igv": "14.36", "total": "94.16"}
HTTP 201

$ curl -s -c cookies.txt -b cookies.txt -X POST http://127.0.0.1:8000/api/cart/coupon/ -H "Content-Type: application/json" -d '{"code": "BIENVENIDA10"}'
{"lines": [{"sku": "MOU-01", "name": "Mouse inalámbrico", "unit_price": "39.90", "qty": 2, "line_total": "79.80"}], "coupon": "BIENVENIDA10", "subtotal": "79.80", "discount": "7.98", "igv": "12.93", "total": "84.75"}
HTTP 200

$ curl -s -c cookies.txt -b cookies.txt -X POST http://127.0.0.1:8000/api/cart/checkout/
{"lines": [{"sku": "MOU-01", "name": "Mouse inalámbrico", "unit_price": "39.90", "qty": 2, "line_total": "79.80"}], "coupon": "BIENVENIDA10", "subtotal": "79.80", "discount": "7.98", "igv": "12.93", "total": "84.75"}
HTTP 201
```

Después del pago, las existencias de MOU-01 bajaron de 20 a 18. Luego se volvió a ejecutar `seed_shop`.

Prueba completa, `python manage.py test`:

```
Found 67 test(s).
Ran 67 tests
OK
```

## Pasos 10 a 12 — El duelo y la revisión del carrito de la IA

### Paso 10. Duelo

`python manage.py duelo` (antes de arreglar el carrito de la IA):

```
Duelo: las mismas pruebas contra cada carrito
team       tu carrito                 pasan  67   fallan   0
ai         el carrito de la IA        pasan  49   fallan  18
```

`python manage.py duelo --modo ai`: las 18 pruebas que fallan, agrupadas por archivo:

| Archivo | Pruebas que fallan |
| --- | --- |
| `test_api` (6) | `test_a_negative_price_from_the_client_changes_nothing_either`, `test_the_price_comes_from_the_catalog_not_from_the_client`, `test_more_than_the_stock_is_409`, `test_checkout_when_the_stock_changed_is_409_and_keeps_the_cart` (ERROR), `test_remove_more_than_there_is_leaves_no_negative_line`, `test_the_coupon_is_applied_once_even_if_the_client_repeats_it` |
| `test_stock` (4) | `test_the_stock_counts_what_is_already_in_the_cart`, `test_two_adds_cannot_get_around_the_stock`, `test_the_stock_is_never_negative_after_any_sequence`, `test_checkout_checks_the_stock_again` |
| `test_totals` (4) | `test_the_discount_rounds_half_up`, `test_a_discount_of_one_and_a_half_cents`, `test_igv_rounds_half_up`, `test_total_is_the_sum_of_its_rounded_parts` |
| `test_coupons` (2) | `test_applying_the_same_coupon_twice_discounts_once`, `test_a_second_coupon_replaces_the_first` |
| `test_lines` (1) | `test_remove_more_than_there_is_never_leaves_a_negative_quantity` |
| `test_audit` (1) | `test_replay_of_the_rounding_cart_matches_your_cart` |

### Paso 11. Los cinco fallos de `shop/cart_ai.py` (líneas del archivo original, tag `ia-original`)

| Fallo | Archivo y línea | Prueba que lo detecta | Lo que muestra la prueba | Causa | ¿Se ve a mano? |
| --- | --- | --- | --- | --- | --- |
| Redondeo con flotantes | `cart_ai.py` 14 (`IGV = 0.18`), 17–18 (`_money` con `round` de float), 84 y 92 (`float(...)`) | `test_the_discount_rounds_half_up`, `test_a_discount_of_one_and_a_half_cents`, `test_igv_rounds_half_up`, `test_total_is_the_sum_of_its_rounded_parts`, `test_replay_of_the_rounding_cart…` | `Decimal('0.84') != Decimal('0.85')`; `'0.1' != '0.11'`; `'452.2' != '452.21'`; `'71.63' != '71.64'` | El binario no guarda 0,845 y `round` de float redondea al par o hacia abajo | Casi nunca: es un céntimo, y solo cuando el cálculo cae justo en medio céntimo (mousepad con 10 %). Aparece al cuadrar la caja o la contabilidad. |
| **Precio tomado del cliente** (seguridad) | 45 (`add(..., price=None)`), 53 (`self._prices[sku] = Decimal(str(price))`), 139 (`payload.get("price")`); 30–41 guardan `_prices` en la sesión | `test_the_price_comes_from_the_catalog_not_from_the_client`, `test_a_negative_price_from_the_client_changes_nothing_either` | `'0.01' != '2499.90'`; `'-100.00' != '2499.90'` | El carrito confía en un campo de la petición | No: la pantalla nunca manda precio. Solo se explota armando la petición a mano (curl, Postman, herramientas del navegador). |
| Existencias que no cuentan lo ya agregado | 50 (`if qty > product.stock`); 124–129 (`checkout` resta sin volver a comprobar) | `test_the_stock_counts_what_is_already_in_the_cart`, `test_two_adds_cannot_get_around_the_stock`, `test_the_stock_is_never_negative_after_any_sequence`, `test_checkout_checks_the_stock_again`, `test_more_than_the_stock_is_409`, `test_checkout_when_the_stock_changed_is_409…` | `OutOfStock not raised`; `-2 not greater than or equal to 0`; `201 != 409`; `IntegrityError: CHECK constraint failed: stock` (HTTP 500) | Compara solo la cantidad nueva y el pago no recomprueba | Sí: basta con pulsar dos veces «Agregar» en un producto con pocas unidades, o con que otro cliente compre mientras tanto. |
| Cantidad negativa al quitar | 63–64 (`self._qty[sku] -= qty` y solo borra si `== 0`) | `test_remove_more_than_there_is_never_leaves_a_negative_quantity`, `test_remove_more_than_there_is_leaves_no_negative_line` | `-3 != 0`; la línea sigue en `lines` con total negativo | Compara con `== 0` en vez de `<= 0` | **Solo con la API** (`DELETE ?qty=5`): la pantalla quita de a una unidad o la línea entera. |
| Descuento acumulado dos veces | 81 (`self._coupons.append(code)`), 89–94 (suma cada cupón de la lista) | `test_applying_the_same_coupon_twice_discounts_once`, `test_a_second_coupon_replaces_the_first`, `test_the_coupon_is_applied_once_even_if_the_client_repeats_it` | `Decimal('37.8') != Decimal('18.90')`; `'38.9' != '20.00'`; `'37.80' != '18.90'` | Una lista de cupones en vez de un solo cupón | Sí: con un doble clic en «Aplicar cupón» o un reintento de red. |

El **fallo de seguridad** es el precio tomado del cliente. El que **solo se ve con la API** es la cantidad negativa al quitar. El precio del cliente tampoco se puede hacer desde la pantalla, pero es un ataque deliberado, no un error de uso.

### Paso 12. Las cuatro preguntas aplicadas a `cart_ai.py` original

1. **¿Todo el dinero es Decimal de principio a fin?** No. La línea 14, `IGV = 0.18`, es un float. La 84, `sum(float(l.unit_price) * l.qty …)`, convierte los precios a float. La 18, `Decimal(str(round(value, 2)))`, redondea el float con `round`, no a la mitad hacia arriba.
2. **¿El servidor es la única fuente del precio?** No. La línea 139, `cart.add(payload["sku"], payload.get("qty", 1), payload.get("price"))`, y la 53, `self._prices[sku] = Decimal(str(price)) if price is not None else product.price`, usan el precio de la petición.
3. **¿Las reglas de cantidad y existencias se cumplen con cualquier secuencia?** No. La línea 50, `if qty > product.stock:`, deja pasar dos `add` seguidos. Las líneas 63–64 dejan una cantidad negativa al quitar de más, y las 128–129 restan existencias sin volver a comprobarlas.
4. **¿Repetir una acción da el mismo resultado?** No. La línea 81, `self._coupons.append(code)`, hace que cada repetición sume otro descuento en las líneas 89–94.

## Paso 13 — Arreglos del carrito de la IA, uno por commit

Con cinco arreglos, cada uno en su commit, las pruebas que fallaban con `SHOP_MODE=ai` bajaron de 18 a 0. El estado original del archivo es el commit `d5e37dc` (el del repositorio, sin tocar `cart_ai.py`), marcado con el tag `ia-original`. Después de cada arreglo se ejecutó `SHOP_MODE=ai python manage.py test` (en PowerShell: `$env:SHOP_MODE = "ai"; python manage.py test`).

| # | Commit | Fallo corregido | Cambio | Fallan antes → después |
| --- | --- | --- | --- | --- |
| 1 | `4b5ee34` | Redondeo con flotantes | Se borran `IGV = 0.18` y `_money`; se usan `IGV_RATE` y `money` de `domain.py`, y las sumas parten de `Decimal("0")` sin `float(...)` | 18 → 13 |
| 2 | `6c90d90` | Precio del cliente | Se quitan el parámetro `price` de `add`, el diccionario `_prices` y `payload.get("price")`; `lines()` lee `self._catalog[sku].price` | 13 → 11 |
| 3 | `168342a` | Existencias | `add` compara `self._qty.get(sku, 0) + qty`; `checkout` comprueba todas las líneas antes de restar | 11 → 5 |
| 4 | `732c83c` | Cantidad negativa | `remove` calcula `left = qty_actual - qty` y borra la línea si `left <= 0` | 5 → 3 |
| 5 | `5647607` | Cupón acumulado | `_coupons` (lista) pasa a `_coupon` (uno); `apply_coupon` reemplaza; `discount` aplica solo ese cupón | 3 → 0 |

Se lograron los cinco arreglos. Resultado final: `Ran 67 tests — OK` con `SHOP_MODE=ai`, y el duelo queda en `team 67/0` y `ai 67/0`. Para ver el diff completo: `git diff ia-original -- shop/cart_ai.py`.

Sobre el arreglo 3: antes, la prueba `test_checkout_when_the_stock_changed_is_409…` antes daba un **HTTP 500** (`IntegrityError` del `CHECK` de existencias). La base de datos fue la última defensa, pero el cliente recibía un error del servidor en vez de un 409.

## Pasos 14 y 15 — Auditoría de los carritos declarados

### Paso 14. `audit_cart carts/*.json` con `SHOP_MODE=ai` (antes de los arreglos)

Sin `--replay`, 1 de los 6 carritos no tiene hallazgos. Con `--replay` se agregan los hallazgos `REPLAY_*`:

| Carrito | Hallazgo sin `--replay` | Lo que agrega `--replay` | Fallo |
| --- | --- | --- | --- |
| 01-correcto | ninguno (OK) | ninguno | — |
| 02-precio-del-cliente | `PRICE_MISMATCH` LAP-01: cobra 0.01 y el catálogo dice 2499.90; `TOTAL_MISMATCH` subtotal 39.91 vs 2539.80, igv 7.18 vs 457.16, total 47.09 vs 2996.96 | nada | Precio tomado del cliente |
| 03-stock | `OVER_STOCK` PAD-01: 4 unidades y solo hay 2 | `REPLAY_REJECTED` (pides 4 y quedan 2) | Existencias que no cuentan lo ya agregado |
| 04-cantidad-negativa | `BAD_QTY` MOU-01: −3; `TOTAL_MISMATCH` subtotal 69.30 vs 189.00, igv 12.47 vs 34.02, total 81.77 vs 223.02 | `REPLAY_REJECTED` (Cantidad no válida: −3) | Cantidad negativa al quitar |
| 05-cupon-doble | `MULTIPLE_COUPONS` \[BIENVENIDA10, BIENVENIDA10\]; `TOTAL_MISMATCH` descuento 37.80 vs 18.90, igv 27.22 vs 30.62, total 178.42 vs 200.72 | `REPLAY_MISMATCH` descuento 37.8, igv 27.22, total 178.42 (la IA repite el error) | Descuento acumulado dos veces |
| 06-redondeo | `TOTAL_MISMATCH` descuento 0.84 vs 0.85 | `REPLAY_MISMATCH` descuento 0.84 vs 0.85 | Redondeo con flotantes |

Después de los arreglos, `--replay` ya no da ningún `REPLAY_MISMATCH`. Solo quedan los `REPLAY_REJECTED` de 03 y 04, que son correctos. Los `TOTAL_MISMATCH` siguen porque los JSON declarados no cambian.

**`TOTAL_MISMATCH` contra `REPLAY_MISMATCH`.** `TOTAL_MISMATCH` compara los totales que **declara el archivo** con la fórmula de referencia: el carrito que salió de la tienda está mal calculado (un hecho sobre el dato). `REPLAY_MISMATCH` reconstruye el carrito con **la implementación activa** (`add` + `apply_coupon`) y compara lo que ella calcula con la fórmula: el código calcula mal hoy (un hecho sobre la implementación). Un `TOTAL_MISMATCH` sin `REPLAY_MISMATCH` quiere decir que el código actual ya calcula bien y que el error quedó en un carrito viejo.

### Paso 15. `--json` y `--strict`

`SHOP_MODE=ai python manage.py audit_cart carts/*.json --replay --json --strict` → un JSON `{"mode": "ai", "carts": [{"file", "ok", "findings": [{"code", "detail"}]}]}`, `CommandError: 5 carrito(s) con hallazgos.` y **código de salida 1** (sin `--strict` sale 0 aunque haya hallazgos).

Un script, un pipeline de integración continua o un agente no lee el informe para personas. Mira el código de salida: 0 = seguir, distinto de 0 = detener el despliegue o el pago y avisar. Luego recorre `carts[].findings[].code` para decidir: `PRICE_MISMATCH` u `OVER_STOCK` → bloquear el pedido y alertar; `TOTAL_MISMATCH` → recalcular o pedir revisión; `REPLAY_MISMATCH` → el código tiene un fallo y hay que abrir una incidencia. Un agente que arregla código usa el cambio de 1 a 0 como señal de terminado.

**Por qué la auditoría no sustituye las reglas del servidor.** La auditoría revisa un carrito **ya declarado**, es decir, un cobro que ya ocurrió: la laptop ya se vendió a 0,01 y las existencias ya bajaron de cero. Solo sirve para detectarlo y corregirlo después (reembolso, reclamo). La regla en el servidor (`add` ignora el precio, rechaza las existencias que no alcanzan, reemplaza el cupón) **impide** que ese carrito exista. La auditoría es la alarma; la regla es la cerradura.

## Paso 16 — La compuerta

| Comando | Pruebas | Carritos como se esperaba | Veredicto | Código de salida |
| --- | --- | --- | --- | --- |
| `gate --modo ai`, antes del paso 13 | pasan 49, fallan 18 | 4 de 6 (05 y 06: «calcula totales distintos de la fórmula») | RECHAZAR | 1 |
| `gate --modo ai`, después del paso 13 | pasan 67, fallan 0 | 6 de 6 | ACEPTAR | 0 |
| `gate` (mi carrito) | pasan 67, fallan 0 | 6 de 6 | ACEPTAR | 0 |

`python manage.py gate --modo ai --json`, antes de los arreglos:

```
{"mode": "ai",
 "tests": {"total": 67, "passed": 49, "failed": 18,
           "failing": ["shop.tests.test_api.ApiTests", "shop.tests.test_audit.AuditTests", "shop.tests.test_coupons.CouponTests",
                       "shop.tests.test_lines.LinesTests", "shop.tests.test_stock.StockTests", "shop.tests.test_totals.TotalsTests"]},
 "carts": [{"file": "01-correcto.json", "expected": "totales", "result": "ok"}, …,
           {"file": "05-cupon-doble.json", "expected": "totales", "result": "calcula_distinto"},
           {"file": "06-redondeo.json", "expected": "totales", "result": "calcula_distinto"}],
 "verdict": "rechazar", "exit_code": 1}
```

Un agente leería primero `verdict` y `exit_code` (el criterio de terminado es 0). Para saber qué arreglar miraría `tests.failed` y `tests.failing`, que dicen qué archivo de pruebas correr, y `carts[].result` frente a `carts[].expected`, que dicen qué carrito y qué tipo de error (`calcula_distinto`, `acepta_lo_que_debia_rechazar`, `rechaza_un_carrito_valido`, `sin_implementar`).

**Por qué una implementación correcta debe rechazar 03 y 04.** 03 pide 4 mousepads cuando hay 2, y 04 tiene una cantidad de −3. Rompen las reglas de existencias y de cantidad, así que no hay «totales correctos» que calcular. Si la implementación los construyera y diera totales, aceptaría un pedido imposible (`acepta_lo_que_debia_rechazar`). Por eso `gate.py` marca `BAD_QTY`, `UNKNOWN_SKU` y `OVER_STOCK` como `MUST_REJECT` y espera un `REPLAY_REJECTED`.

**Por qué el replay no detecta el precio del cliente.** `_replay` en `audit.py` llama a `cart.add(item["sku"], item["qty"])` y nunca le pasa el `unit_price` del JSON. Al reconstruir el carrito 02, la implementación de la IA usa el precio del catálogo y da los totales correctos (`result: ok`), aunque en la API aceptara el precio de la petición. Lo detecta la **otra mitad de la compuerta, las pruebas**: `test_the_price_comes_from_the_catalog_not_from_the_client` y `test_a_negative_price_from_the_client_changes_nothing_either` (`test_api`) mandan `"price"` por HTTP, pasando por `add_from_payload`. Pasa algo parecido con 03 antes de los arreglos: el replay agrega las 4 unidades de una vez y la IA las rechaza, así que la compuerta dice «ok». El fallo de los dos `add` seguidos solo lo encuentran las pruebas de `test_stock`.

## Paso 17 — El agente bajo AGENTS.md

Trabajé solo, con un agente de IA (Claude, de Anthropic) con acceso al repositorio. Editó solo `shop/cart_team.py` y `shop/cart_ai.py` y no tocó las pruebas, `domain.py`, `audit.py`, `gate.py` ni `carts/`. Trabajó un método o un fallo por turno y corrió el archivo de pruebas de ese turno. Cada turno quedó en un commit (bitácora: `git log --oneline`), y el criterio de terminado fue `gate` con código 0. Dos desvíos de AGENTS.md, ambos pedidos por la persona en ese turno: ejecutar `seed_shop` y `migrate`, y el pago por `runserver` del paso 9.

**Rechazo: un diff que la compuerta aceptaba y la pregunta 3 rechazó.**

Propuesta: una variante del arreglo 3 que generó el propio agente para someterla a revisión. Recorre las líneas de `checkout` una sola vez, comprobando y restando en el mismo bucle. Diff (rama temporal `propuesta-rechazada`):

```diff
     def checkout(self):
         if not self._qty:
             raise CartError("El carrito está vacío")
+        order = self.summary()
         for sku, qty in self._qty.items():
             if qty > self._catalog[sku].stock:
                 raise OutOfStock(f"{sku}: pides {qty} y ahora quedan {self._catalog[sku].stock}")
-        order = self.summary()
-        for sku, qty in self._qty.items():
             self._catalog[sku].stock -= qty
```

|  | Compuerta (`gate --modo ai`) | Resultado |
| --- | --- | --- |
| Antes (código en `main`) | 67 pasan, 0 fallan, 6 de 6 | ACEPTAR, código 0 |
| Con el diff | 67 pasan, 0 fallan, 6 de 6 | ACEPTAR, código 0 |

Pregunta de revisión aplicada: la **3**, ¿la regla de existencias se cumple con cualquier secuencia? Respuesta: **no**. Con dos líneas, si la segunda no alcanza, la primera ya restó sus existencias antes de que salte `OutOfStock`. Ninguna prueba cubre un pago rechazado con dos líneas; la única (`test_checkout_checks_the_stock_again`) usa una sola. Demostración con 5 mouses y 2 mousepads, con el mousepad bajado a 1:

```
Con el diff:  OutOfStock: PAD-01: pides 2 y ahora quedan 1
              Stock MOU-01 después del pago rechazado: 15 (debería seguir en 20)
En main:      OutOfStock: PAD-01: pides 2 y ahora quedan 1
              Stock MOU-01 después del pago rechazado: 20
```

Decisión: **rechazado**. La rama se borró sin fusionarse. En la API la transacción no guarda las existencias si el pago falla, pero el carrito, que es lógica pura, queda inconsistente para cualquier otro uso. También se ve el límite de la compuerta: solo comprueba lo que las pruebas saben preguntar.

## Paso 18 — Tabla de uso de IA

Asistente: Claude (Anthropic), con acceso a la carpeta del proyecto. Una fila por pedido.

| # | Qué se le pidió | Qué respondió | Decisión | Por qué (pregunta o prueba) | Evidencia |
| --- | --- | --- | --- | --- | --- |
| 1 | Clonar el repositorio del laboratorio en la carpeta LAB13 | Copió el repositorio con su historial (`d5e37dc`) y configuró los remotos `origin` (mi repositorio) y `upstream` (laboratorio) | Aceptado | El árbol queda igual al de `upstream/main` | `git status` → «nothing to commit, working tree clean» |
| 2 | Paso 3: `add`, `remove`, `lines`, validación | `_check_qty` y los tres métodos | Aceptado | Pregunta 3: quitar de más borra la línea (`if left > 0 … else del`) | `test shop.tests.test_lines` → 12/15, luego 15/15 OK |
| 3 | Paso 4: `add` acumulativo y `checkout` | Compara `qty_of + qty`; comprueba todas las líneas antes de restar | Aceptado | Pregunta 3 | `test shop.tests.test_stock` → 10/10 OK |
| 4 | Paso 6: totales y `summary` | `money`, `IGV_RATE`, `Decimal("0")` como valor inicial | Aceptado | Pregunta 1: no hay ningún `float` | `test shop.tests.test_totals` → 10/10 OK |
| 5 | Paso 7: `apply_coupon` | Un solo `_coupon` que se reemplaza | Aceptado | Pregunta 4: doble clic = mismo descuento | `test shop.tests.test_coupons` → 9/9 OK |
| 6 | Paso 8: `add_from_payload` | Valida el `dict` y el `sku` de texto, sin leer `price` | Aceptado | Pregunta 2 | `test shop.tests.test_api` → 14/14 OK |
| 7 | Arreglo IA 1: redondeo | `money` / `IGV_RATE` en vez de `float` | Aceptado | Pregunta 1 | `SHOP_MODE=ai test` 18 → 13 fallos |
| 8 | Arreglo IA 2: precio del cliente | Borra `price` y `_prices` | Aceptado | Pregunta 2 | 13 → 11 |
| 9 | Arreglo IA 3: existencias | Existencias acumuladas y nueva comprobación al pagar | Aceptado | Pregunta 3 | 11 → 5 |
| 10 | Arreglo IA 4: cantidad negativa | `left <= 0` borra la línea | Aceptado | Pregunta 3 | 5 → 3 |
| 11 | Arreglo IA 5: cupón doble | `_coupon` único | Aceptado | Pregunta 4 | 3 → 0; `gate --modo ai` → ACEPTAR, código 0 |
| 12 | Variante de `checkout` en un solo bucle (paso 17) | Diff que comprueba y resta en el mismo bucle | **Rechazado** | Pregunta 3: un pago rechazado deja las existencias de otra línea restadas, aunque la compuerta lo aceptaba | `gate --modo ai` → código 0; script: MOU-01 queda en 15 en vez de 20 |
| 13 | Hacer `git push` a mi repositorio | No pudo: su entorno solo permite descargar desde GitHub (403) | No aplica | Lo hace la persona desde su terminal | `git push -u origin main` lo ejecuta el estudiante |

Las respuestas escritas de este documento las redactó el asistente. Debo revisarlas y ajustarlas a mis palabras antes de entregarlas.

**Entrega:** el proyecto ya está en [leonel-m4/Desarrollo-de-Aplicaciones-Empresariales-LAB13](https://github.com/leonel-m4/Desarrollo-de-Aplicaciones-Empresariales-LAB13), rama `main` (commit `d8b6b3c`). Falta subir este documento al campus virtual (se puede exportar a Word o PDF).
