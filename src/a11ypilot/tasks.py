"""Phase C 任务集：25 个任务，覆盖购买/导航/筛选/表单/心愿单/故障恢复/购后。

每个 Task 三要素：
- plan：五原语动作脚本（gold 路径；ScriptedPolicy 下确定性执行）；
- fail_once：一次性故障注入规格（错误恢复类任务的触发器）；
- accept：对 BrowserState 的验收断言（goal 的机器可查形式）。

套件级设计约束（哨兵测试逐任务固化）：
- 每任务的快照累计 token 足量 ⇒ no-compress 臂在 450 预算下必然溢出
  （三方关系 no-compress=1 / 两压缩臂=0 的前提）；
- 站点图事实备忘：item 页只有 Add to cart / View cart 链接——跨页跳转一律用
  goto 原语（历史教训：脚本里对 item 页写 click:Back to search 会触发 giveup）。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .fake_browser import BrowserState
from .harness import LONG_TASK_PLAN

MOUSE = "Wireless Mouse M100"
KEYBOARD = "Mechanical Keyboard K7"
HUB = "Limited deal: USB-C Hub"


def default_accept(st: BrowserState) -> bool:
    """默认验收：订单成立。"""
    return st.order_id is not None


@dataclass
class Task:
    name: str
    category: str
    goal: str
    plan: list[str]
    accept: Callable[[BrowserState], bool] | None = None
    fail_once: set[str] = field(default_factory=set)

    def __post_init__(self):
        if self.accept is None:
            self.accept = default_accept

    def accepts(self, browser) -> bool:
        """验收入口：断言以 BrowserState 视角书写，运行时接收 browser。"""
        return self.accept(browser.state)


TASKS: dict[str, Task] = {}


def _register(task: Task) -> None:
    TASKS[task.name] = task


# ---- purchase（多步购买）----

_register(Task(
    "long-checkout-15", "purchase",
    "从首页绕路促销页后下单无线鼠标（含一次故障恢复）",
    list(LONG_TASK_PLAN),
    lambda st: st.order_id is not None and st.cart == [MOUSE],
    fail_once={"Add to cart"},
))

_register(Task(
    "two-item-cart", "purchase",
    "鼠标与键盘各买一件后合并下单",
    [
        "goto:search", f"click:{MOUSE}", "click:Add to cart",
        "goto:search", f"click:{KEYBOARD}", "click:Add to cart",
        "goto:home", "goto:cart", "click:Checkout",
        "type:email|buyer@example.com", "type:full name|Yixi Wang",
        "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [MOUSE, KEYBOARD],
))

_register(Task(
    "deals-hub-buy", "purchase",
    "从今日优惠进入并购买 USB-C Hub",
    [
        "goto:home", "goto:deals", f"click:{HUB}", "click:Add to cart",
        "goto:home", "goto:promo", "click:Back to search", "goto:cart",
        "click:Checkout",
        "type:email|hub@example.com", "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [HUB],
))

_register(Task(
    "keyboard-direct", "purchase",
    "直购机械键盘（含姓名字段）",
    [
        "goto:search", f"click:{KEYBOARD}", "click:Add to cart",
        "goto:home", "goto:promo", "click:Back to search", "goto:cart",
        "click:Checkout",
        "type:email|kb@example.com", "type:full name|Yixi Wang",
        "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [KEYBOARD],
))

_register(Task(
    "hub-and-mouse-duo", "purchase",
    "跨优惠页与搜索页凑单两件商品",
    [
        "goto:home", "goto:deals", f"click:{HUB}", "click:Add to cart",
        "goto:search", f"click:{MOUSE}",
        "click:Add to cart", "goto:home", "goto:cart", "click:Checkout",
        "type:email|duo@example.com", "type:full name|Yixi Wang",
        "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [HUB, MOUSE],
))

_register(Task(
    "canonical-keyboard-detour", "purchase",
    "键盘版长程购买（含促销绕路与故障恢复）",
    [
        "goto:home", "goto:promo", "click:Back to search",
        "type:query|mechanical keyboard", "click:Go",
        f"click:{KEYBOARD}", "click:Add to cart", "goto:cart",
        "click:Checkout", "type:email|kbd@example.com",
        "type:full name|Yixi Wang", "click:Place order",
        "extract:order id", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [KEYBOARD],
    fail_once={"Add to cart"},
))

_register(Task(
    "mouse-rebuy-after-explore", "purchase",
    "探索促销与商品页后回头完成鼠标购买",
    [
        "goto:home", "goto:promo", "click:Back to search",
        f"click:{MOUSE}", "goto:deals", f"click:{HUB}", "goto:search",
        f"click:{MOUSE}", "click:Add to cart", "goto:home", "goto:cart",
        "click:Checkout", "type:email|rebuy@example.com",
        "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [MOUSE],
))

# ---- navigation（导航探索噪声）----

_register(Task(
    "promo-bounce-long", "navigation",
    "首页/促销/搜索间多轮跳转的探索任务（无购买）",
    [
        "goto:home", "goto:promo", "click:Back to search", "goto:home",
        "goto:promo", "click:Back to search", "goto:home", "goto:search",
        f"click:{MOUSE}", "goto:promo", "goto:home", "goto:search",
        f"click:{MOUSE}", "goto:home", "done",
    ],
    lambda st: True,
))

_register(Task(
    "deals-explore-bounce", "navigation",
    "优惠页与商品详情间往返浏览",
    [
        "goto:home", "goto:deals", f"click:{HUB}", "goto:home",
        "goto:deals", f"click:{HUB}", "goto:search",
        f"click:{KEYBOARD}", "goto:deals", f"click:{HUB}", "goto:home",
        "goto:search", "goto:deals", f"click:{HUB}", "done",
    ],
    lambda st: True,
))

_register(Task(
    "deep-navigation-tour", "navigation",
    "全站点遍历游览（无副作用目标）",
    [
        "goto:home", "goto:promo", "click:Back to search", "goto:filter",
        "goto:deals", f"click:{HUB}", "goto:wishlist", "goto:orders",
        "goto:review", "goto:login", "goto:home", "goto:search",
        f"click:{MOUSE}", "goto:cart", "done",
    ],
    lambda st: not st.cart and st.order_id is None,
))

# ---- filter/search ----

_register(Task(
    "filter-budget-buy", "filter",
    "按价格上限筛选后购买鼠标",
    [
        "goto:filter", "type:max price|50", "click:Apply filters",
        f"click:{MOUSE}", "click:Add to cart", "goto:home", "goto:cart",
        "click:Checkout", "type:email|filter@example.com",
        "click:Place order", "done",
    ],
    lambda st: st.filter_applied == "50" and st.order_id is not None,
))

_register(Task(
    "search-type-go-buy", "filter",
    "输入查询词触发搜索后购买键盘",
    [
        "goto:search", "type:query|mechanical keyboard", "click:Go",
        f"click:{KEYBOARD}", "click:Add to cart", "goto:promo",
        "click:Back to search", "goto:cart", "click:Checkout",
        "type:email|go@example.com", "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.form.get("query") == "mechanical keyboard",
))

_register(Task(
    "filter-then-deals-compare", "filter",
    "筛选结果与优惠页对比后各买一件",
    [
        "goto:filter", "type:max price|50", "click:Apply filters",
        f"click:{MOUSE}", "click:Add to cart", "goto:deals",
        f"click:{HUB}", "click:Add to cart",
        "goto:home", "goto:cart", "click:Checkout",
        "type:email|cmp@example.com", "type:full name|Yixi Wang",
        "click:Place order", "done",
    ],
    lambda st: st.filter_applied == "50"
    and st.order_id is not None and st.cart == [MOUSE, HUB],
))

# ---- form（表单/认证）----

_register(Task(
    "login-checkout", "form",
    "先登录再完成下单",
    [
        "goto:login", "type:email|yixi@example.com", "type:password|hunter2",
        "click:Sign in", "goto:search", f"click:{MOUSE}", "click:Add to cart",
        "goto:cart", "click:Checkout", "type:email|yixi@example.com",
        "click:Place order", "done",
    ],
    lambda st: st.logged_in and st.order_id is not None,
))

_register(Task(
    "review-after-purchase", "form",
    "下单后留评",
    [
        "goto:search", f"click:{MOUSE}", "click:Add to cart",
        "click:View cart", "click:Checkout", "type:email|rev@example.com",
        "click:Place order", "goto:home", "goto:review",
        "type:comment|Great mouse!",
        "click:Submit review", "done",
    ],
    lambda st: st.order_id is not None and st.reviews == ["Great mouse!"],
))

_register(Task(
    "login-wishlist-checkout", "form",
    "登录→心愿单→移入购物车→下单 全链路",
    [
        "goto:login", "type:email|wl@example.com", "type:password|hunter2",
        "click:Sign in", "goto:wishlist", "type:item name|" + MOUSE,
        "click:Save item", "type:item name|" + KEYBOARD, "click:Save item",
        "click:Move all to cart", "goto:cart", "click:Checkout",
        "type:email|wl@example.com", "click:Place order", "done",
    ],
    lambda st: st.logged_in and st.order_id is not None
    and st.cart == [MOUSE, KEYBOARD],
))

_register(Task(
    "review-before-purchase", "form",
    "先留评再完成购买的混合任务",
    [
        "goto:review", "type:comment|Browsing first", "click:Submit review",
        "goto:search", f"click:{MOUSE}", "click:Add to cart",
        "goto:home", "goto:cart", "click:Checkout",
        "type:email|mix@example.com", "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.reviews == ["Browsing first"],
))

# ---- wishlist ----

_register(Task(
    "wishlist-manage-only", "wishlist",
    "维护心愿单（保存三件，不结算）",
    [
        "goto:wishlist", "type:item name|" + MOUSE, "click:Save item",
        "goto:home", "goto:search", "goto:wishlist",
        "type:item name|" + KEYBOARD, "click:Save item",
        "goto:home", "goto:deals", "goto:wishlist",
        "type:item name|" + HUB, "click:Save item",
        "goto:home", "goto:search", "goto:wishlist", "done",
    ],
    lambda st: st.wishlist == [MOUSE, KEYBOARD, HUB] and not st.cart,
))

_register(Task(
    "wishlist-to-cart-buy", "wishlist",
    "心愿单一键移入购物车后下单",
    [
        "goto:wishlist", "type:item name|" + MOUSE, "click:Save item",
        "goto:home", "goto:promo", "click:Back to search", "goto:wishlist",
        "click:Move all to cart", "goto:cart", "click:Checkout",
        "type:email|wlc@example.com", "click:Place order",
        "extract:order id", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [MOUSE] and not st.wishlist,
))

# ---- error recovery（故障恢复）----

_register(Task(
    "recover-add-to-cart", "error-recovery",
    "加购点击遭遇元素分离故障，经状态机恢复",
    [
        "goto:home", "goto:promo", "click:Back to search",
        f"click:{MOUSE}", "click:Add to cart", "goto:home",
        "goto:search", f"click:{MOUSE}", "goto:cart",
        "click:Checkout", "type:email|rec@example.com",
        "click:Place order", "extract:order id", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [MOUSE],
    fail_once={"Add to cart"},
))

_register(Task(
    "recover-two-failures", "error-recovery",
    "两个不同元素各注入一次故障",
    [
        "goto:home", "goto:promo", "click:Back to search",
        f"click:{MOUSE}", "click:Add to cart", "click:View cart",
        "click:Checkout", "type:email|rec2@example.com",
        "type:full name|Yixi Wang", "click:Place order",
        "extract:order id", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [MOUSE],
    fail_once={"Add to cart", "Checkout"},
))

_register(Task(
    "recover-with-detour", "error-recovery",
    "故障恢复叠加促销绕路（长程记忆压力）",
    [
        "goto:home", "goto:promo", "click:Back to search",
        f"click:{MOUSE}", "click:Add to cart", "goto:home",
        "goto:search", "goto:cart", "click:Checkout",
        "type:email|det@example.com", "click:Place order", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [MOUSE],
    fail_once={"Add to cart"},
))

_register(Task(
    "recover-checkout-click", "error-recovery",
    "Checkout 按钮故障注入下的完整购买",
    [
        "goto:home", "goto:promo", "click:Back to search",
        f"click:{KEYBOARD}", "click:Add to cart", "click:View cart",
        "click:Checkout", "type:email|rcc@example.com",
        "type:full name|Yixi Wang", "click:Place order",
        "extract:order id", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [KEYBOARD],
    fail_once={"Checkout"},
))

# ---- post-purchase ----

_register(Task(
    "order-history-verify", "post-purchase",
    "下单后在订单历史页核验",
    [
        "goto:home", "goto:orders", "goto:search", f"click:{MOUSE}",
        "click:Add to cart", "goto:home", "goto:promo",
        "click:Back to search", "goto:cart", "click:Checkout",
        "type:email|hist@example.com", "click:Place order",
        "goto:orders", "extract:last order", "done",
    ],
    lambda st: st.order_id is not None,
))

_register(Task(
    "orders-empty-then-purchase", "post-purchase",
    "先查看空订单历史，购买后再核验",
    [
        "goto:orders", "goto:home", "goto:search", f"click:{KEYBOARD}",
        "click:Add to cart", "goto:cart", "click:Checkout",
        "type:email|empty@example.com", "type:full name|Yixi Wang",
        "click:Place order", "goto:orders", "extract:last order", "done",
    ],
    lambda st: st.order_id is not None and st.cart == [KEYBOARD],
))


def suite_tasks() -> list[Task]:
    return list(TASKS.values())
