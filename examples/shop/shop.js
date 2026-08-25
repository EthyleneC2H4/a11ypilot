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

/* ---- Phase C 扩展页（B1：与 FakeBrowser 站点图语义逐字对齐，只增不改）---- */

function getWishlist() {
  try { return JSON.parse(sessionStorage.getItem("wishlist") || "[]"); } catch (e) { return []; }
}

function setWishlist(items) {
  sessionStorage.setItem("wishlist", JSON.stringify(items));
}

/* login 页：Sign in 校验非空后写 logged_in 并回 home（对齐 Fake.click 分支）*/
function initLoginPage() {
  document.getElementById("sign-in").addEventListener("click", () => {
    const err = document.getElementById("form-error");
    const email = document.getElementById("email").value;
    const password = document.getElementById("password").value;
    if (!email || !password) {
      err.hidden = false;
      err.textContent = "ERROR: form invalid: email and password required";
      return;
    }
    err.hidden = true;
    sessionStorage.setItem("logged_in", "1");
    location.href = "home.html";
  });
}

/* filter 页：Apply filters 记录 max price 并停留本页（对齐 Fake 简化语义）*/
function initFilterPage() {
  const render = () => {
    const v = sessionStorage.getItem("filter_max_price");
    document.getElementById("filter-status").textContent =
      v ? "filtered by max price: " + v : "no filter applied";
  };
  render();
  document.getElementById("apply-filters").addEventListener("click", () => {
    const v = document.getElementById("max-price").value;
    sessionStorage.setItem("filter_max_price", v);
    render();
  });
}

/* wishlist 页：CART 锚点随购物车更新；Save item / Move all to cart 对齐 Fake 分支 */
function initWishlistPage() {
  function renderWishlist() {
    const items = getWishlist();
    document.getElementById("wishlist-line").textContent =
      items.length ? items.join(", ") : "empty wishlist";
  }
  function renderCartAnchor() {
    /* 与 FakeBrowser._render wishlist 分支逐字对齐："n items [a, b]" */
    const cart = getCart();
    const text = "CART: " + cart.length + " items [" + cart.join(", ") + "]";
    const anchor = document.querySelector("[data-anchor]");
    if (anchor) {
      anchor.dataset.anchor = text;
      anchor.textContent = "Your cart: " + cart.length + " item(s)";
    }
  }
  renderWishlist();
  renderCartAnchor();
  document.getElementById("save-item").addEventListener("click", () => {
    const err = document.getElementById("wishlist-error");
    const name = document.getElementById("item-name").value;
    if (!name) {
      err.hidden = false;
      err.textContent = "ERROR: form invalid: item name required";
      return;
    }
    err.hidden = true;
    const items = getWishlist();
    items.push(name);
    setWishlist(items);
    renderWishlist();
  });
  document.getElementById("move-all-to-cart").addEventListener("click", () => {
    const err = document.getElementById("wishlist-error");
    const items = getWishlist();
    if (!items.length) {
      err.hidden = false;
      err.textContent = "ERROR: wishlist empty";
      return;
    }
    err.hidden = true;
    setCart(getCart().concat(items));
    setWishlist([]);
    renderWishlist();
    renderCartAnchor();
  });
}

/* orders 页：读最近订单号展示（LAST_ORDER_LINE 对齐）*/
function initOrdersPage() {
  const oid = sessionStorage.getItem("order_id");
  document.getElementById("orders-line").textContent =
    oid ? "last order: " + oid : "no orders yet";
}

/* review 页：comment 必填校验（对齐 Fake Submit review 分支）*/
function initReviewPage() {
  document.getElementById("submit-review").addEventListener("click", () => {
    const err = document.getElementById("review-error");
    const comment = document.getElementById("comment").value;
    if (!comment) {
      err.hidden = false;
      err.textContent = "ERROR: form invalid: comment required";
      return;
    }
    err.hidden = true;
    let reviews = [];
    try { reviews = JSON.parse(sessionStorage.getItem("reviews") || "[]"); } catch (e) {}
    reviews.push(comment);
    sessionStorage.setItem("reviews", JSON.stringify(reviews));
    err.hidden = false;
    err.textContent = "review submitted, thank you";
  });
}
