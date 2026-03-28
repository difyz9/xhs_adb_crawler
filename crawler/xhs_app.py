"""
xhs_app.py — 小红书 App 高层操作封装：
  - 启动 / 确保在前台
  - 搜索关键词
  - 浏览首页信息流
  - 打开笔记详情
  - 返回上一页
  - 等待界面加载
"""

import time
import logging
import re
from typing import List, Optional, Tuple
import xml.etree.ElementTree as ET

import config
from crawler.adb_device import ADBDevice, ADBError

logger = logging.getLogger(__name__)

# ── 已知 resource-id 片段（跨版本兼容匹配）──────────────────────────────
_RES_SEARCH_BAR   = ("search_bar", "search_input", "searchbar", "search_edit",
                     "search_text", "et_search")
_RES_SEARCH_BTN   = ("search_btn", "search_button", "iv_search", "btn_search",
                     "search_icon")
_RES_NOTE_ITEM    = ("note_item", "feed_item", "card_item", "explore_item",
                     "note_card")
_RES_COMMENT_AREA = ("comment", "review", "comment_list", "rv_comment")

_NOTE_ACTIONS = {
    "like": {
        "keywords": ("点赞", "liked", "like"),
        "active_keywords": ("已点赞", "取消点赞", "liked"),
        "res_keywords": ("like", "digg", "praise"),
    },
    "collect": {
        "keywords": ("收藏", "favorite", "bookmark", "collect"),
        "active_keywords": ("已收藏", "取消收藏", "已收", "bookmarked", "favorited"),
        "res_keywords": ("collect", "favorite", "bookmark", "fav"),
    },
}


def _res_contains(node: ET.Element, *keywords) -> bool:
    rid = (node.get("resource-id") or "").lower()
    return any(k in rid for k in keywords)


def _text(node: ET.Element) -> str:
    return (node.get("text") or "").strip()


class XHSApp:
    """小红书 App 自动化操作封装。"""

    def __init__(self, device: ADBDevice):
        self.device = device
        self._screen_w, self._screen_h = 1080, 1920  # 默认值，连接后更新
        self._prev_ime: str = ""                      # 启动前的输入法，退出时恢复

    # ──────────────────────────────────────────────────────────────────────
    # 初始化 & 启动
    # ──────────────────────────────────────────────────────────────────────

    def setup(self):
        """初始化设备信息（需在 device.auto_select_device() 之后调用）。"""
        try:
            self._screen_w, self._screen_h = self.device.get_screen_size()
        except ADBError as e:
            logger.warning("获取屏幕尺寸失败: %s，使用默认值", e)

    def launch(self, force_restart: bool = False):
        """启动小红书，并自动切换到 ADBKeyboard。"""
        # 切换输入法（记录原输入法，退出时可恢复）
        self._prev_ime = self.device.switch_to_adb_keyboard()

        if force_restart:
            self.device.stop_app(config.XHS_PACKAGE)
            time.sleep(1)
        if not self.device.is_app_foreground(config.XHS_PACKAGE):
            logger.info("启动小红书 App ...")
            self.device.launch_app(config.XHS_PACKAGE, config.XHS_MAIN_ACTIVITY)
            self._dismiss_splash()
        else:
            logger.info("小红书已在前台")

    def quit(self):
        """退出爬虫，恢复原输入法。"""
        self.device.restore_ime(self._prev_ime)

    def _dismiss_splash(self):
        """尝试关闭启动广告 / 权限弹窗。"""
        time.sleep(config.WAIT_LONG)
        for _ in range(3):
            root = self.device.dump_ui()
            # 常见按钮文本
            for btn_text in ("跳过", "我知道了", "同意", "允许", "知道了", "×"):
                if self.device.tap_by_text(root, btn_text, exact=True):
                    logger.debug("关闭弹窗: %s", btn_text)
                    time.sleep(0.8)
                    break
            else:
                break  # 没有弹窗，退出循环

    # ──────────────────────────────────────────────────────────────────────
    # 搜索
    # ──────────────────────────────────────────────────────────────────────

    def search(self, keyword: str) -> bool:
        """
        在小红书中搜索关键词，进入搜索结果页。
        返回 True 表示成功进入搜索结果。
        """
        logger.info("搜索关键词: %s", keyword)
        root = self.device.dump_ui()

        # ── 1. 尝试点击搜索入口 ──────────────────────────────────────────
        if not self._tap_search_entry(root):
            logger.warning("未找到搜索入口，尝试点击顶部搜索区域")
            # fallback：点击屏幕顶部中间区域
            self.device.tap(self._screen_w // 2, int(self._screen_h * 0.06))
            time.sleep(config.WAIT_MEDIUM)

        # ── 2. 输入关键词 ────────────────────────────────────────────────
        root = self.device.dump_ui()
        search_box = self._find_search_input(root)
        if search_box is not None:
            self.device.tap_node(search_box)
            time.sleep(0.5)

        # 清空已有内容
        self.device.clear_text()
        self.device.input_text(keyword)
        time.sleep(0.5)

        # ── 3. 点击搜索/确认 ─────────────────────────────────────────────
        self.device.key_event("KEYCODE_ENTER")
        time.sleep(config.WAIT_MEDIUM)

        # ── 4. 确认进入搜索结果页 ────────────────────────────────────────
        root = self.device.dump_ui()
        return self._is_search_result_page(root)

    def _tap_search_entry(self, root: ET.Element) -> bool:
        """点击首页搜索入口（放大镜图标或搜索框）。"""
        for node in root.iter("node"):
            if _res_contains(node, *_RES_SEARCH_BTN):
                self.device.tap_node(node)
                time.sleep(config.WAIT_MEDIUM)
                return True
        # 通过描述 / 文本匹配
        for node in root.iter("node"):
            desc = (node.get("content-desc") or "").lower()
            if "搜索" in desc or "search" in desc:
                self.device.tap_node(node)
                time.sleep(config.WAIT_MEDIUM)
                return True
        return False

    def _find_search_input(self, root: ET.Element) -> Optional[ET.Element]:
        """找到搜索输入框节点。"""
        for node in root.iter("node"):
            cls = node.get("class", "")
            if "EditText" in cls:
                return node
            if _res_contains(node, *_RES_SEARCH_BAR):
                return node
        return None

    def _is_search_result_page(self, root: ET.Element) -> bool:
        """判断当前是否是搜索结果页。"""
        texts = [n.get("text", "") for n in root.iter("node")]
        keywords = ("笔记", "用户", "话题", "全部", "最新", "最热")
        return any(k in texts for k in keywords)

    def switch_search_result_tab(self, tab_name: str) -> bool:
        """在搜索结果页切换到指定页签，例如“视频”或“图文”。"""
        root = self.device.dump_ui()
        candidates = []
        for node in root.iter("node"):
            text = _text(node)
            desc = (node.get("content-desc") or "").strip()
            if tab_name not in text and tab_name not in desc:
                continue
            if node.get("clickable") != "true" and node.get("selected") != "true":
                continue
            bounds = self.device.get_node_bounds(node)
            if not bounds:
                continue
            x1, y1, x2, y2 = bounds
            score = 0
            if node.get("selected") == "true":
                score += 3
            if y2 <= int(self._screen_h * 0.3):
                score += 2
            score += max(0, int(self._screen_h * 0.3) - y1)
            candidates.append((score, node))

        if not candidates:
            logger.warning("未找到搜索结果页签: %s", tab_name)
            return False

        candidates.sort(key=lambda item: item[0], reverse=True)
        node = candidates[0][1]
        if node.get("selected") == "true":
            logger.info("搜索结果已在%s页签", tab_name)
            return True

        self.device.tap_node(node)
        time.sleep(config.WAIT_MEDIUM)
        logger.info("已切换到搜索结果%s页签", tab_name)
        return True

    # ──────────────────────────────────────────────────────────────────────
    # 浏览搜索结果 / 首页信息流
    # ──────────────────────────────────────────────────────────────────────

    # 点击笔记卡片时需要跳过的文字（这些是 UI 功能按钮或推荐区块，不是笔记卡片）
    _NOTE_ITEM_NOISE = {
        "问一问", "关注", "发消息", "私信", "举报",
        "更多", "分享", "收藏", "点赞",
        "相关搜索", "相关笔记", "热门搜索", "更多推荐",
        "猜你喜欢", "为你推荐",
    }

    def get_note_items_on_screen(self, root: ET.Element) -> List[ET.Element]:
        """
        获取当前屏幕上所有笔记卡片/条目节点。
        返回可点击的容器节点列表。

        过滤规则：
          1. 节点自身文本不能是已知 UI 按钮
          2. 节点尺寸要足够大（笔记卡片至少占屏幕宽度 1/3）
        """
        min_w = self._screen_w // 3   # 笔记卡片最小宽度
        min_h = 80                    # 笔记卡片最小高度(px)

        items = []

        # ── 策略 1：resource-id 匹配 ───────────────────────────────────
        for node in root.iter("node"):
            if _res_contains(node, *_RES_NOTE_ITEM):
                if node.get("clickable") == "true":
                    if self._is_valid_note_card(node, min_w, min_h):
                        items.append(node)
        if items:
            return items

        # ── 策略 2：可点击容器 + 含图片文字 + 尺寸过滤 ────────────────
        for node in root.iter("node"):
            cls = node.get("class", "")
            if node.get("clickable") != "true":
                continue
            if not ("FrameLayout" in cls or "LinearLayout" in cls
                    or "CardView" in cls or "RelativeLayout" in cls):
                continue
            # 自身文本 OR 任意子节点文本是已知按钮则跳过
            if self._subtree_has_noise(node, self._NOTE_ITEM_NOISE):
                continue
            # 尺寸过滤
            if not self._is_valid_note_card(node, min_w, min_h):
                continue
            # 子节点里有 ImageView 且有 TextView
            all_cls = [c.get("class", "") for c in node.iter()]
            has_img  = any("ImageView" in c for c in all_cls)
            has_text = any("TextView"  in c for c in all_cls)
            if has_img and has_text:
                items.append(node)

        return items

    @staticmethod
    def _subtree_has_noise(node: ET.Element, noise_set: set) -> bool:
        """检查节点及所有后代节点中是否有噪音文本（问一问 等 UI 按钮）。"""
        for child in node.iter():
            t = (child.get("text") or "").strip()
            if t in noise_set:
                return True
        return False

    @staticmethod
    def _is_valid_note_card(node: ET.Element,
                             min_w: int, min_h: int) -> bool:
        """通过 bounds 判断节点是否足够大（排除小按钮）。"""
        from crawler.adb_device import ADBDevice
        bounds = ADBDevice.get_node_bounds(node)
        if not bounds:
            return False
        x1, y1, x2, y2 = bounds
        return (x2 - x1) >= min_w and (y2 - y1) >= min_h

    def get_note_titles_on_screen(self, root: ET.Element) -> List[str]:
        """提取当前屏幕所有笔记标题文本（用于去重）。"""
        titles = []
        for node in root.iter("node"):
            rid = (node.get("resource-id") or "").lower()
            if any(k in rid for k in ("title", "note_title")):
                t = _text(node)
                if t:
                    titles.append(t)
        return titles

    def open_note_by_index(self, index: int) -> bool:
        """
        点击搜索结果/信息流中第 index 条笔记（从 0 开始）。
        返回是否成功进入详情页。
        """
        root = self.device.dump_ui()
        items = self.get_note_items_on_screen(root)
        if index >= len(items):
            logger.warning("当前屏幕仅 %d 条笔记，无法打开第 %d 条", len(items), index)
            return False
        self.device.tap_node(items[index])
        time.sleep(config.WAIT_LONG)
        return self._is_note_detail_page(self.device.dump_ui())

    def open_note_by_deeplink(self, note_id: str) -> bool:
        """通过深链接直接打开笔记详情页。"""
        url = config.XHS_NOTE_DEEPLINK.format(note_id=note_id)
        logger.info("深链接打开笔记: %s", url)
        self.device.open_deeplink(url)
        return self._is_note_detail_page(self.device.dump_ui())

    def _is_note_detail_page(self, root: ET.Element) -> bool:
        """判断当前是否在笔记详情页（图文或视频均适用）。"""
        for node in root.iter("node"):
            rid = (node.get("resource-id") or "").lower()
            if any(k in rid for k in ("desc", "content", "note_desc",
                                       "comment_input", "comment_bar",
                                       "notecontenttext",    # 视频笔记正文
                                       "matrixnicknameview"  # 视频笔记作者
                                       )):
                return True
        return False

    # ──────────────────────────────────────────────────────────────────────
    # 笔记详情页操作
    # ──────────────────────────────────────────────────────────────────────

    def perform_note_actions(self, like: bool = False, collect: bool = False) -> dict:
        """
        在当前笔记详情页执行点赞/收藏。

        返回形如 {"like": bool, "collect": bool} 的结果。
        """
        results = {"like": False, "collect": False}
        if like:
            results["like"] = self.ensure_note_action("like")
        if collect:
            results["collect"] = self.ensure_note_action("collect")
        return results

    def ensure_note_action(self, action: str) -> bool:
        """确保当前笔记已执行指定动作；若已是激活状态则不重复点击。"""
        if action not in _NOTE_ACTIONS:
            raise ValueError(f"不支持的动作: {action}")

        for attempt in range(3):
            root = self.device.dump_ui()
            button = self._find_note_action_button(root, action)
            if button is None and attempt == 0:
                # 长文/评论区滚动后，先尝试回到互动按钮更容易出现的位置。
                self.device.scroll_up(500)
                time.sleep(config.WAIT_SHORT)
                continue
            if button is None:
                if action == "like" and self._is_video_note_detail(root):
                    logger.warning("未找到点赞按钮，改用视频双击点赞")
                    if self._double_tap_video_like(root):
                        logger.info("已执行视频双击点赞")
                        return True
                logger.warning("未找到%s按钮", "点赞" if action == "like" else "收藏")
                return False

            if self._is_note_action_active(button, action):
                logger.info("当前笔记已%s，跳过重复点击",
                            "点赞" if action == "like" else "收藏")
                return True

            self.device.tap_node(button)
            time.sleep(config.WAIT_MEDIUM)

            verify_root = self.device.dump_ui()
            verify_button = self._find_note_action_button(verify_root, action)
            if verify_button is None or self._is_note_action_active(verify_button, action):
                logger.info("当前笔记已执行%s",
                            "点赞" if action == "like" else "收藏")
                return True

        logger.warning("执行%s后未能确认状态变更",
                       "点赞" if action == "like" else "收藏")
        return False

    def _find_note_action_button(self, root: ET.Element, action: str) -> Optional[ET.Element]:
        """在详情页中查找点赞/收藏按钮，兼容底部工具栏与视频右侧操作栏。"""
        action_meta = _NOTE_ACTIONS[action]
        candidates = []

        for node in root.iter("node"):
            if node.get("clickable") != "true":
                continue

            desc = (node.get("content-desc") or "").strip().lower()
            text = _text(node).lower()
            rid = (node.get("resource-id") or "").lower()
            haystack = " ".join(part for part in (desc, text, rid) if part)
            if not haystack:
                continue

            if not any(keyword in haystack for keyword in action_meta["keywords"]):
                if not any(keyword in rid for keyword in action_meta["res_keywords"]):
                    continue

            bounds = self.device.get_node_bounds(node)
            if not bounds:
                continue

            score = self._score_note_action_candidate(node, action, haystack, bounds)
            if score <= 0:
                continue
            candidates.append((score, node))

        if not candidates:
            return None

        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def _is_video_note_detail(self, root: ET.Element) -> bool:
        """判断当前详情页是否是视频笔记。"""
        for node in root.iter("node"):
            cls = node.get("class", "")
            rid = (node.get("resource-id") or "").lower()
            desc = (node.get("content-desc") or "").lower()
            if any(name in cls for name in ("VideoView", "SurfaceView", "TextureView")):
                return True
            if any(key in rid for key in ("matrixnicknameview", "notecontenttext")):
                return True
            if "播放" in desc or "video" in desc:
                return True
        return False

    def _double_tap_video_like(self, root: ET.Element) -> bool:
        """在视频区域双击，作为点赞按钮缺失时的回退方案。"""
        target = self._get_video_like_tap_point(root)
        if not target:
            return False
        self.device.double_tap(*target)
        time.sleep(config.WAIT_MEDIUM)
        return True

    def _get_video_like_tap_point(self, root: ET.Element) -> Optional[Tuple[int, int]]:
        """优先取视频播放器区域中心，否则回退到屏幕上半区域中心。"""
        candidates = []
        for node in root.iter("node"):
            cls = node.get("class", "")
            if not any(name in cls for name in ("VideoView", "SurfaceView", "TextureView")):
                continue
            bounds = self.device.get_node_bounds(node)
            if not bounds:
                continue
            x1, y1, x2, y2 = bounds
            area = max(0, x2 - x1) * max(0, y2 - y1)
            if area <= 0:
                continue
            candidates.append((area, ((x1 + x2) // 2, (y1 + y2) // 2)))

        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]

        return self._screen_w // 2, int(self._screen_h * 0.4)

    def _score_note_action_candidate(self, node: ET.Element, action: str,
                                     haystack: str,
                                     bounds: Tuple[int, int, int, int]) -> int:
        """根据详情页常见布局为动作按钮打分，降低误点到其他入口的概率。"""
        action_meta = _NOTE_ACTIONS[action]
        x1, y1, x2, y2 = bounds
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        score = 0

        if any(keyword in haystack for keyword in action_meta["keywords"]):
            score += 4
        if any(keyword in haystack for keyword in action_meta["active_keywords"]):
            score += 2
        if node.get("class", "").endswith("Button"):
            score += 2
        if cy >= int(self._screen_h * 0.72):
            score += 3
        if cx >= int(self._screen_w * 0.72):
            score += 2

        # 顶部工具栏或分享面板里的同名入口通常不是真正的详情互动按钮。
        if cy <= int(self._screen_h * 0.2):
            score -= 3
        if x2 - x1 < self._screen_w * 0.08 and cy < int(self._screen_h * 0.55):
            score -= 2

        return score

    @staticmethod
    def _is_note_action_active(node: ET.Element, action: str) -> bool:
        """基于 selected/checked/content-desc 进行最佳努力的激活态判断。"""
        if node.get("selected") == "true" or node.get("checked") == "true":
            return True

        action_meta = _NOTE_ACTIONS[action]
        desc = (node.get("content-desc") or "").strip().lower()
        text = _text(node).lower()
        haystack = f"{desc} {text}"
        return any(keyword in haystack for keyword in action_meta["active_keywords"])

    def tap_comment_icon(self) -> bool:
        """
        点击评论图标，打开评论面板。
        适用于视频笔记（右侧图标）和图文笔记（底部评论按钮）。

        策略优先级：
          1. content-desc 含「评论」的可点击节点（最精确）
          2. 文本匹配「X条评论」的可点击节点
          3. 待补充：video_comment.xml 确认 resource-id 后可精确定位
        """
        root = self.device.dump_ui()

        # 策略 1：content-desc 含"评论"，优先取最靠右的（视频侧边栏）
        candidates = []
        for node in root.iter("node"):
            if node.get("clickable") != "true":
                continue
            desc = (node.get("content-desc") or "")
            rid  = (node.get("resource-id") or "").lower()
            if "评论" in desc or "comment" in rid:
                center = self.device.get_node_center(node)
                if center:
                    candidates.append((center[0], node))
        if candidates:
            candidates.sort(key=lambda x: -x[0])   # 最靠右优先
            self.device.tap_node(candidates[0][1])
            time.sleep(config.WAIT_MEDIUM)
            return True

        # 策略 2：文本含「X条评论」的可点击节点
        for node in root.iter("node"):
            if node.get("clickable") != "true":
                continue
            t = (node.get("text") or "").strip()
            if re.search(r"\d+\s*条评论", t):
                self.device.tap_node(node)
                time.sleep(config.WAIT_MEDIUM)
                return True

        logger.debug("未找到评论图标，将改用滚动方式")
        return False

    def scroll_to_comments(self) -> bool:
        """
        在笔记详情页向下滚动，直到进入评论区（出现"评论"相关文字）。
        """
        for _ in range(5):
            root = self.device.dump_ui()
            if self._is_comment_area_visible(root):
                return True
            self.device.scroll_down(400)
            time.sleep(config.WAIT_SHORT)
        return False

    def _is_comment_area_visible(self, root: ET.Element) -> bool:
        """判断评论区是否在当前视图中。"""
        for node in root.iter("node"):
            t   = _text(node)
            rid = (node.get("resource-id") or "").lower()
            if "评论" in t or any(k in rid for k in _RES_COMMENT_AREA):
                return True
        return False

    def scroll_comments(self):
        """在评论区向下翻页。"""
        self.device.scroll_down(config.SCROLL_STEP_PX)
        time.sleep(config.WAIT_SHORT)

    def go_back(self):
        """返回上一页。"""
        self.device.back()
        time.sleep(config.WAIT_MEDIUM)

    # ──────────────────────────────────────────────────────────────────────
    # 首页 / Tab 导航
    # ──────────────────────────────────────────────────────────────────────

    def go_home(self):
        """返回小红书首页。"""
        self.device.home()
        time.sleep(0.5)
        self.launch()

    def switch_to_tab(self, tab_name: str):
        """
        切换到指定底部 Tab（如 "首页", "发现", "消息", "我"）。
        """
        root = self.device.dump_ui()
        for node in root.iter("node"):
            desc = (node.get("content-desc") or "").strip()
            t    = _text(node)
            if tab_name in desc or tab_name in t:
                cls = node.get("class", "")
                if node.get("clickable") == "true" or "Tab" in cls:
                    self.device.tap_node(node)
                    time.sleep(config.WAIT_MEDIUM)
                    return
        logger.warning("未找到 Tab: %s", tab_name)

    # ──────────────────────────────────────────────────────────────────────
    # URL & note_id 提取
    # ──────────────────────────────────────────────────────────────────────

    def extract_note_url(self) -> tuple:
        """
        在笔记详情页尝试获取 note_url 和 note_id。

        方式 1（快速）：从 dumpsys activity top 提取当前 intent URI
        方式 2（可靠）：点击分享按钮 → 在分享面板找 URL 文本 / 复制链接 → 读 toast
        返回 (note_id, note_url)
        """
        # ── 方式 1：activity intent ──────────────────────────────────────
        note_id = self._note_id_from_activity()
        if note_id:
            url = f"https://www.xiaohongshu.com/explore/{note_id}"
            logger.info("activity 提取 note_id: %s", note_id)
            return note_id, url

        # ── 方式 2：分享面板 ─────────────────────────────────────────────
        note_id, url = self._note_url_via_share()
        if url:
            logger.info("分享面板提取 url: %s", url)
        return note_id, url

    def _note_id_from_activity(self) -> str:
        """从 dumpsys activity top 解析当前笔记 ID。"""
        try:
            output = self.device.shell("dumpsys activity top")
            # 深链接格式：xhsdiscover://item/detail?id=<note_id>
            m = re.search(r'detail\?id=([0-9a-f]{16,})', output, re.IGNORECASE)
            if m:
                return m.group(1)
            # URL 格式：/explore/<note_id>
            m = re.search(r'/explore/([0-9a-f]{16,})', output, re.IGNORECASE)
            if m:
                return m.group(1)
        except ADBError as e:
            logger.debug("dumpsys 提取失败: %s", e)
        return ""

    def _note_url_via_share(self) -> tuple:
        """
        点击分享按钮，在分享面板中寻找 URL：
          1. 分享面板打开后直接扫描是否有 URL 文本
          2. 若无，点击「复制链接」，再扫 toast
        最后关闭分享面板（back），保持在笔记详情页。
        """
        # ── 1. 找到并点击分享按钮 ────────────────────────────────────────
        root = self.device.dump_ui()
        if not self._tap_share_button(root):
            logger.debug("未找到分享按钮")
            return "", ""
        time.sleep(config.WAIT_MEDIUM)

        # ── 2. 扫描分享面板内容 ──────────────────────────────────────────
        root = self.device.dump_ui()
        url = self._find_url_in_ui(root)

        if not url:
            # ── 3. 点击「复制链接」──────────────────────────────────────
            tapped = False
            for kw in ("复制链接", "复制", "Copy Link"):
                if self.device.tap_by_text(root, kw, exact=True):
                    tapped = True
                    break
            if tapped:
                time.sleep(config.WAIT_SHORT)
                root = self.device.dump_ui()
                url = self._find_url_in_ui(root)

        # ── 4. 关闭分享面板，回到笔记详情 ───────────────────────────────
        self.device.back()
        time.sleep(config.WAIT_SHORT)

        if not url:
            return "", ""

        note_id = self._parse_note_id(url)
        return note_id, url

    def _tap_share_button(self, root: ET.Element) -> bool:
        """找到分享按钮并点击。"""
        # content-desc 或 resource-id 含 share / 分享
        for node in root.iter("node"):
            desc = (node.get("content-desc") or "").lower()
            rid  = (node.get("resource-id") or "").lower()
            if any(k in desc for k in ("分享", "share")) or \
               any(k in rid  for k in ("share", "forward")):
                self.device.tap_node(node)
                return True
        return False

    @staticmethod
    def _find_url_in_ui(root: ET.Element) -> str:
        """在 UI 树中寻找小红书 URL 文本。"""
        for node in root.iter("node"):
            t = (node.get("text") or "").strip()
            if any(domain in t for domain in
                   ("xiaohongshu.com", "xhslink.com", "xhsdiscover://")):
                return t
        return ""

    @staticmethod
    def _parse_note_id(url: str) -> str:
        """从 URL 中解析 note_id。"""
        m = re.search(r'/explore/([0-9a-f]{16,})', url, re.IGNORECASE) or \
            re.search(r'[?&]id=([0-9a-f]{16,})', url, re.IGNORECASE)
        return m.group(1) if m else ""

    # ──────────────────────────────────────────────────────────────────────
    # 辅助
    # ──────────────────────────────────────────────────────────────────────

    def wait_loading(self, timeout: float = 5.0):
        """等待加载动画消失（检测进度条/加载中文字）。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root = self.device.dump_ui()
            loading = False
            for node in root.iter("node"):
                desc = (node.get("content-desc") or "").lower()
                t    = _text(node).lower()
                if "加载" in t or "loading" in desc:
                    loading = True
                    break
            if not loading:
                return
            time.sleep(0.5)
