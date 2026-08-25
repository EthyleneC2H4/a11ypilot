/* ShopLocal mock 店面共享逻辑：sessionStorage 状态 + data-anchor 锚点声明。
 * 与 FakeBrowser 站点图语义逐字对齐（可访问名、CART/FORM 锚点格式、订单号公式）。 */

function getCart() {
  try { return JSON.parse(sessionStorage.getItem("cart") || "[]"); } catch (e) { return []; }
}

function setCart(items) {
  sessionStorage.setItem("cart", JSON.stringify(items));
}

/* FakeBrowser 对齐：ORD-{sum(ord(c)) % 9000 + 1000}，确定性 */
function orderIdFor(email) {
  let s = 0;
  for (const c of email) s += c.charCodeAt(0);
  return "ORD-" + (s % 9000 + 1000);
}

/* item 页：渲染商品名（来自 ?product=）并维护 CART 锚点 */
function initItemPage() {
  const params = new URLSearchParams(location.search);
  const product = params.get("product") || "Wireless Mouse M100";
  document.getElementById("product-name").textContent = product;
  renderCartAnchor();
  document.getElementById("add-to-cart").addEventListener("click", () => {
    const items = getCart();
    items.push(product);
    setCart(items);
    renderCartAnchor();
  });
}

function renderCartAnchor() {
  const n = getCart().length;
  const anchor = document.querySelector("[data-anchor]");
  /* 与 FakeBrowser._render 逐字对齐：item 页 "n item(s)" */
  if (anchor) {
    anchor.dataset.anchor = "CART: " + n + " item(s)";
    anchor.textContent = "CART: " + n + " item(s)";
  }
}

/* cart 页：列表 + Checkout */
function initCartPage() {
  renderCartList();
  document.getElementById("checkout").addEventListener("click", () => {
    location.href = "checkout.html";
  });
}

function renderCartList() {
  const items = getCart();
  const anchor = document.querySelector("[data-anchor]");
  /* FakeBrowser 对齐：cart 页 "n items [a, b]" */
  const text = "CART: " + items.length + " items [" + items.join(", ") + "]";
  if (anchor) {
    anchor.dataset.anchor = text;
    anchor.textContent = "Your cart: " + items.length + " item(s)";
  }
  const list = document.getElementById("cart-list");
  if (list) list.textContent = items.length ? items.join("; ") : "empty";
}

/* checkout 页：FORM 锚点随输入更新；Place order 校验 email 后跳 confirm */
function initCheckoutPage() {
  const formState = {};
  function renderFormAnchor() {
    const filled = Object.entries(formState).map(([k, v]) => k + "=" + v).join(", ") || "empty";
    const anchor = document.querySelector("[data-anchor]");
    if (anchor) {
      anchor.dataset.anchor = "FORM: " + filled;
      anchor.textContent = "FORM: " + filled;
    }
  }
  renderFormAnchor();
  for (const id of ["email", "full name"]) {
    const el = document.getElementById(id);
    el.addEventListener("input", () => {
      formState[id] = el.value;
      renderFormAnchor();
    });
  }
  document.getElementById("place-order").addEventListener("click", () => {
    const err = document.getElementById("form-error");
    if (!formState["email"]) {
      err.hidden = false;
      err.textContent = "ERROR: form invalid: email required";
      return;
    }
    err.hidden = true;
    sessionStorage.setItem("order_id", orderIdFor(formState["email"]));
    location.href = "confirm.html";
  });
}

/* confirm 页：读订单号展示 */
function initConfirmPage() {
  const oid = sessionStorage.getItem("order_id");
  document.getElementById("order-line").textContent =
    oid ? "order id: " + oid : "no order yet";
}
