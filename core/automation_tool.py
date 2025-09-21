"""
游戏自动化工具类 - 改进版
参考 MaaFramework 设计，提升通用性和稳定性
保持原有接口不变，增强内部实现
"""

import time
import random
import sys
import ctypes
from typing import Tuple, Optional, List, Dict, Any, Union
from abc import ABC, abstractmethod
from enum import Enum
import threading
from pathlib import Path

import cv2
import numpy as np
import mss
import pyautogui
import pygetwindow as gw
import logging


class InputMethod(Enum):
    """输入方法枚举 - 参考 MaaFramework 的设计"""
    PYAUTOGUI = "pyautogui"  # 类似 Seize 模式
    WIN32_MESSAGE = "win32_message"  # 类似 SendMessage 模式
    WIN32_SEIZE = "win32_seize"  # 真正的 Seize 模式
    PYDIRECTINPUT = "pydirectinput"  # 使用 PyDirectInput（对部分 Unity 更兼容）
    TOUCH_INJECTION = "touch_injection"  # Windows 指针/触摸注入（Win10+/Win8+）


class ScreencapMethod(Enum):
    """截图方法枚举"""
    MSS = "mss"
    PYAUTOGUI = "pyautogui"
    WIN32_GDI = "win32_gdi"


class MatchMethod(Enum):
    """匹配方法枚举"""
    TEMPLATE_MATCH = "template_match"
    FEATURE_MATCH = "feature_match"
    COLOR_MATCH = "color_match"


class BaseScreenCapture(ABC):
    """截图基类 - 参考 MaaFramework 的模块化设计"""
    
    @abstractmethod
    def capture_region(self, bbox: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
        """截取指定区域"""
        pass


class MSSScreenCapture(BaseScreenCapture):
    """MSS 截图实现"""
    
    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.MSSScreenCapture")
    
    def capture_region(self, bbox: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
        """截取指定区域 - 优化版本"""
        left, top, right, bottom = bbox
        width = right - left
        height = bottom - top
        
        if width <= 0 or height <= 0:
            self.logger.error(f"无效的截图区域: {bbox}")
            return None
        
        try:
            with mss.mss() as sct:
                # 使用更精确的区域定义
                monitor = {
                    "left": max(0, left), 
                    "top": max(0, top), 
                    "width": width, 
                    "height": height
                }
                sct_img = sct.grab(monitor)
                
                # 优化颜色空间转换
                img = np.frombuffer(sct_img.raw, dtype=np.uint8)
                img = img.reshape((height, width, 4))
                img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                return img
        except Exception as e:
            self.logger.error(f"MSS截图失败: {e}")
            return None


class PyAutoGUIScreenCapture(BaseScreenCapture):
    """PyAutoGUI 截图实现 - 备用方案"""
    
    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.PyAutoGUIScreenCapture")
    
    def capture_region(self, bbox: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
        try:
            left, top, right, bottom = bbox
            width = right - left
            height = bottom - top
            
            screenshot = pyautogui.screenshot(region=(left, top, width, height))
            img = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)
            return img
        except Exception as e:
            self.logger.error(f"PyAutoGUI截图失败: {e}")
            return None


class BaseInputController(ABC):
    """输入控制器基类 - 参考 MaaFramework 的输入抽象"""
    
    @abstractmethod
    def click(self, x: int, y: int, **kwargs) -> bool:
        """执行点击操作"""
        pass
    
    @abstractmethod
    def move_to(self, x: int, y: int, duration: float = 0.1) -> bool:
        """移动到指定位置"""
        pass

    def cleanup(self) -> None:
        """释放控制器内部状态（默认无操作）"""
        return None


class PyAutoGUIInputController(BaseInputController):
    """PyAutoGUI 输入控制器 - 类似 Seize 模式"""
    
    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.PyAutoGUIInputController")
        # 优化 pyautogui 设置
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.005  # 减少延迟
        
        # 添加输入状态跟踪
        self._last_click_time = 0
        self._min_click_interval = 0.01
    
    def click(self, x: int, y: int, 
              jitter: int = 5, 
              duration_range: Tuple[float, float] = (0.05, 0.12),
              delay_range: Tuple[float, float] = (0.05, 0.2),
              hold_time: Optional[float] = None,
              post_delay: Optional[float] = None) -> bool:
        """优化的点击实现
        参数：
        - hold_time: 可选，按下保持时间（秒）。提供则使用 mouseDown/mouseUp；否则使用 click。
        - post_delay: 可选，点击后固定延时（秒）。优先于 delay_range。
        """
        try:
            # 防止点击过快
            current_time = time.time()
            time_since_last = current_time - self._last_click_time
            if time_since_last < self._min_click_interval:
                time.sleep(self._min_click_interval - time_since_last)
            
            # 添加人性化随机偏移
            actual_x = x + random.randint(-jitter, jitter)
            actual_y = y + random.randint(-jitter, jitter)
            
            # 确保坐标在屏幕范围内
            screen_width, screen_height = pyautogui.size()
            actual_x = max(0, min(screen_width - 1, actual_x))
            actual_y = max(0, min(screen_height - 1, actual_y))
            
            # 更自然的移动曲线
            duration = random.uniform(*duration_range)
            pyautogui.moveTo(actual_x, actual_y, duration=duration, tween=pyautogui.easeInOutQuad)
            
            # 添加微小的点击前停顿
            time.sleep(random.uniform(0.01, 0.03))
            
            # 执行点击/按住
            if hold_time is not None and hold_time > 0:
                pyautogui.mouseDown()
                time.sleep(hold_time)
                pyautogui.mouseUp()
            else:
                pyautogui.click()
            
            # 记录点击时间
            self._last_click_time = time.time()
            
            # 点击后延迟（post_delay 优先）
            if post_delay is not None:
                time.sleep(max(0.0, post_delay))
            else:
                delay = random.uniform(*delay_range)
                time.sleep(delay)
            
            self.logger.debug(f"PyAutoGUI 点击坐标: ({actual_x}, {actual_y}), hold_time={hold_time}, post_delay={post_delay}")
            return True
            
        except Exception as e:
            self.logger.error(f"点击失败: {e}")
            return False
    
    def move_to(self, x: int, y: int, duration: float = 0.1) -> bool:
        """移动到指定位置"""
        try:
            pyautogui.moveTo(x, y, duration=duration, tween=pyautogui.easeInOutQuad)
            return True
        except Exception as e:
            self.logger.error(f"移动失败: {e}")
            return False

    def cleanup(self) -> None:
        """PyAutoGUI 无需特殊清理"""
        return None


class PyDirectInputController(BaseInputController):
    """PyDirectInput 输入控制器 - 对部分 Unity 更兼容"""
    
    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.PyDirectInputController")
        try:
            import pydirectinput
            self.pydirectinput = pydirectinput
            # 配置
            self.pydirectinput.FAILSAFE = True
            self.pydirectinput.PAUSE = 0.005
            self._available = True
        except ImportError:
            self.logger.warning("pydirectinput 未安装，PyDirectInput 控制器不可用")
            self._available = False

        # 状态
        self._last_click_time = 0
        self._min_click_interval = 0.01

    def is_available(self) -> bool:
        return self._available

    def click(self, x: int, y: int, 
              jitter: int = 3,
              duration_range: Tuple[float, float] = (0.03, 0.10),
              hold_time: float = 0.01,
              button: str = 'left',
              post_delay: Optional[float] = None,
              **kwargs) -> bool:
        if not self._available:
            return False
        try:
            # 节流
            now = time.time()
            if now - self._last_click_time < self._min_click_interval:
                time.sleep(self._min_click_interval - (now - self._last_click_time))

            # 轻微抖动
            ax = x + random.randint(-jitter, jitter)
            ay = y + random.randint(-jitter, jitter)
            duration = random.uniform(*duration_range)

            # 移动并按下/抬起（分离 down/up 控制 hold_time）
            self.pydirectinput.moveTo(ax, ay, duration=duration)
            self.pydirectinput.mouseDown(button=button)
            time.sleep(max(0.0, hold_time))
            self.pydirectinput.mouseUp(button=button)

            # 点击后固定延时（如提供）
            if post_delay is not None:
                time.sleep(max(0.0, post_delay))

            self._last_click_time = time.time()
            self.logger.debug(f"PyDirectInput 点击: ({ax}, {ay}), button={button}, hold_time={hold_time}, post_delay={post_delay}")
            return True
        except Exception as e:
            self.logger.error(f"PyDirectInput 点击失败: {e}")
            return False

    def move_to(self, x: int, y: int, duration: float = 0.1) -> bool:
        if not self._available:
            return False
        try:
            self.pydirectinput.moveTo(x, y, duration=duration)
            return True
        except Exception as e:
            self.logger.error(f"PyDirectInput 移动失败: {e}")
            return False

    def cleanup(self) -> None:
        """PyDirectInput 无需特殊清理"""
        return None


class Win32InputController(BaseInputController):
    """Win32 消息输入控制器 - 类似 SendMessage 模式"""
    
    def __init__(self, hwnd: Optional[int] = None):
        self.logger = logging.getLogger(f"{__name__}.Win32InputController")
        self.hwnd = hwnd
        
        # 导入 Windows API
        if sys.platform == "win32":
            try:
                import win32api
                import win32con
                import win32gui
                self.win32api = win32api
                self.win32con = win32con
                self.win32gui = win32gui
                self._available = True
                # ChildWindowFromPointEx 过滤标志
                self.CWP_SKIPINVISIBLE = 0x0001
                self.CWP_SKIPDISABLED = 0x0002
                self.CWP_SKIPTRANSPARENT = 0x0004
            except ImportError:
                self.logger.warning("pywin32 未安装，Win32 输入控制器不可用")
                self._available = False
        else:
            self._available = False
    
    def is_available(self) -> bool:
        """检查是否可用"""
        return self._available and self.hwnd is not None

    def update_hwnd(self, hwnd: Optional[int]):
        """更新目标窗口句柄（窗口重建后必须刷新）"""
        self.hwnd = hwnd

    def cleanup(self) -> None:
        """释放捕获并清空句柄"""
        try:
            if hasattr(self, 'win32gui'):
                try:
                    self.win32gui.ReleaseCapture()
                except Exception:
                    pass
        except Exception:
            pass
        self.hwnd = None

    def _resolve_target_hwnd(self, x: int, y: int) -> int:
        """在顶层窗口内解析实际目标子窗口，跳过不可见/透明控件"""
        target = self.hwnd
        try:
            # 将屏幕坐标转换为顶层窗口客户区坐标
            client_pt = self.win32gui.ScreenToClient(self.hwnd, (x, y))
            # 使用 ChildWindowFromPointEx 跳过不可见/禁用/透明控件
            flags = (self.CWP_SKIPINVISIBLE | self.CWP_SKIPDISABLED | self.CWP_SKIPTRANSPARENT)
            child = self.win32gui.ChildWindowFromPointEx(self.hwnd, client_pt, flags)
            if child:
                target = child
        except Exception as e:
            self.logger.debug(f"解析目标子窗口失败，使用顶层窗口: {e}")
        return target
    
    def click(self, x: int, y: int, hold_time: float = 0.01, post_delay: Optional[float] = None, **kwargs) -> bool:
        """使用 Win32 消息点击（接收屏幕绝对坐标，内部转目标子窗口客户区）"""
        if not self.is_available():
            self.logger.warning("Win32 输入控制器不可用")
            return False
        
        try:
            # 1) 将窗口置前并尝试激活/聚焦
            try:
                self.win32gui.SetForegroundWindow(self.hwnd)
                self.win32gui.BringWindowToTop(self.hwnd)
                self.win32gui.SetActiveWindow(self.hwnd)
            except Exception:
                pass

            # 2) 在顶层窗口内解析实际目标子窗口
            target_hwnd = self._resolve_target_hwnd(x, y)

            # 3) 发送 WM_MOUSEACTIVATE 尝试让窗口进入点击激活态
            try:
                ht_client = getattr(self.win32con, 'HTCLIENT', 1)
                self.win32gui.SendMessage(
                    self.hwnd,
                    self.win32con.WM_MOUSEACTIVATE,
                    target_hwnd,
                    self.win32api.MAKELONG(ht_client, self.win32con.WM_LBUTTONDOWN)
                )
            except Exception:
                pass

            # 4) 尝试设置焦点与捕获
            try:
                self.win32gui.SetFocus(target_hwnd)
            except Exception:
                pass
            try:
                self.win32gui.SetCapture(target_hwnd)
            except Exception:
                pass

            # 5) 将屏幕绝对坐标转换为目标窗口客户区坐标
            try:
                client_x, client_y = self.win32gui.ScreenToClient(target_hwnd, (x, y))
            except Exception:
                client_x, client_y = x, y

            lParam = self.win32api.MAKELONG(client_x, client_y)

            # 6) 发送鼠标移动与按下/抬起（使用 PostMessage 更贴近系统行为）
            try:
                self.win32gui.PostMessage(target_hwnd, self.win32con.WM_MOUSEMOVE, 0, lParam)
                self.win32gui.PostMessage(target_hwnd, self.win32con.WM_LBUTTONDOWN, self.win32con.MK_LBUTTON, lParam)
                time.sleep(max(0.0, hold_time))
                self.win32gui.PostMessage(target_hwnd, self.win32con.WM_LBUTTONUP, 0, lParam)
            finally:
                # 7) 释放捕获
                try:
                    self.win32gui.ReleaseCapture()
                except Exception:
                    pass

            # 可选固定延时，给游戏处理输入
            if post_delay is not None:
                time.sleep(max(0.0, post_delay))
            
            self.logger.debug(f"Win32点击: hwnd=0x{int(self.hwnd):X}, target=0x{int(target_hwnd):X}, screen=({x},{y}) -> client=({client_x},{client_y}), hold_time={hold_time}, post_delay={post_delay}")
            return True
        except Exception as e:
            self.logger.error(f"Win32点击失败: {e}")
            return False
    
    def move_to(self, x: int, y: int, duration: float = 0.1) -> bool:
        """Win32 鼠标移动（通过消息）"""
        if not self.is_available():
            return False
        
        try:
            target_hwnd = self._resolve_target_hwnd(x, y)
            try:
                client_x, client_y = self.win32gui.ScreenToClient(target_hwnd, (x, y))
            except Exception:
                client_x, client_y = x, y
            lParam = self.win32api.MAKELONG(client_x, client_y)
            # 移动使用 PostMessage
            self.win32gui.PostMessage(target_hwnd, self.win32con.WM_MOUSEMOVE, 0, lParam)
            self.logger.debug(f"Win32移动: hwnd=0x{int(self.hwnd):X}, target=0x{int(target_hwnd):X}, screen=({x},{y}) -> client=({client_x},{client_y})")
            return True
        except Exception as e:
            self.logger.error(f"Win32移动失败: {e}")
            return False


class Win32SeizeController(BaseInputController):
    """真正的Seize模式控制器 - 完全参考MaaFramework实现"""
    
    def __init__(self, hwnd: Optional[int] = None):
        self.logger = logging.getLogger(f"{__name__}.Win32SeizeController")
        self.hwnd = hwnd
        
        # 导入Windows API
        if sys.platform == "win32":
            try:
                import win32api
                import win32con
                import win32gui
                import win32process
                self.win32api = win32api
                self.win32con = win32con
                self.win32gui = win32gui
                self.win32process = win32process
                self._available = True
                
                # 获取当前线程ID
                self._current_thread = win32api.GetCurrentThreadId()
                
            except ImportError:
                self.logger.warning("pywin32 未安装，Win32 Seize控制器不可用")
                self._available = False
        else:
            self._available = False
        
        # 定义SendInput结构 - 与MaaFramework完全一致
        from ctypes import wintypes
        # 兼容老版本 Python: wintypes 可能不存在 ULONG_PTR
        try:
            ULONG_PTR = wintypes.ULONG_PTR  # type: ignore[attr-defined]
        except Exception:
            ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32
        
        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG),
                ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR)
            ]
        
        class INPUT(ctypes.Structure):
            class _INPUT(ctypes.Union):
                _fields_ = [("mi", MOUSEINPUT)]
            _anonymous_ = ("_input",)
            _fields_ = [("type", wintypes.DWORD), ("_input", _INPUT)]
        
        self.INPUT = INPUT
        self.MOUSEINPUT = MOUSEINPUT
        
        # Windows常量 - 与MaaFramework一致
        self.INPUT_MOUSE = 0
        self.MOUSEEVENTF_LEFTDOWN = 0x0002
        self.MOUSEEVENTF_LEFTUP = 0x0004
        self.MOUSEEVENTF_RIGHTDOWN = 0x0008
        self.MOUSEEVENTF_RIGHTUP = 0x0010
        self.MOUSEEVENTF_MIDDLEDOWN = 0x0020
        self.MOUSEEVENTF_MIDDLEUP = 0x0040
    
    def is_available(self) -> bool:
        """检查是否可用"""
        return self._available

    def update_hwnd(self, hwnd: Optional[int]):
        """更新目标窗口句柄（窗口重建后必须刷新）"""
        self.hwnd = hwnd

    def cleanup(self) -> None:
        """释放捕获并清空句柄"""
        try:
            if hasattr(self, 'win32gui'):
                try:
                    self.win32gui.ReleaseCapture()
                except Exception:
                    pass
        except Exception:
            pass
        self.hwnd = None
    
    def ensure_foreground(self) -> bool:
        """确保窗口在前台 - 完全参考MaaFramework实现"""
        if not self.hwnd or not self._available:
            return True  # 如果没有指定窗口，就不需要激活
        
        try:
            # 检查是否已经是前台窗口
            if self.win32gui.GetForegroundWindow() == self.hwnd:
                return True
            
            self.logger.info("正在激活目标窗口...")
            
            # MaaFramework的激活序列
            self.win32gui.ShowWindow(self.hwnd, self.win32con.SW_MINIMIZE)
            self.win32gui.ShowWindow(self.hwnd, self.win32con.SW_RESTORE)  
            self.win32gui.SetForegroundWindow(self.hwnd)
            
            # 等待激活完成
            time.sleep(0.1)
            
            # 验证激活结果
            is_foreground = self.win32gui.GetForegroundWindow() == self.hwnd
            if is_foreground:
                self.logger.info("窗口激活成功")
            else:
                self.logger.warning("窗口激活可能失败，但继续执行")
            
            return True
            
        except Exception as e:
            self.logger.error(f"窗口激活失败: {e}")
            return False
    
    def touch_down(self, contact: int, x: int, y: int) -> bool:
        """按下操作 - 完全参考MaaFramework的touch_down实现"""
        if not self._available:
            return False
        
        # 确保窗口在前台
        self.ensure_foreground()
        
        # 直接使用屏幕绝对坐标
        point_x, point_y = x, y
        
        self.logger.info(f"touch_down: contact={contact}, x={x}, y={y}, screen=({point_x}, {point_y})")
        
        # 设置光标位置
        ctypes.windll.user32.SetCursorPos(point_x, point_y)
        
        # 创建INPUT结构
        input_struct = self.INPUT()
        input_struct.type = self.INPUT_MOUSE
        
        # 根据contact选择按键类型 - 与MaaFramework一致
        if contact == 0:
            input_struct.mi.dwFlags = self.MOUSEEVENTF_LEFTDOWN
        elif contact == 1:
            input_struct.mi.dwFlags = self.MOUSEEVENTF_RIGHTDOWN
        elif contact == 2:
            input_struct.mi.dwFlags = self.MOUSEEVENTF_MIDDLEDOWN
        else:
            self.logger.error(f"不支持的contact值: {contact}")
            return False
        
        # 发送输入
        result = ctypes.windll.user32.SendInput(1, ctypes.byref(input_struct), ctypes.sizeof(self.INPUT))
        
        if result != 1:
            self.logger.error(f"SendInput失败: {result}")
            return False
        
        return True
    
    def touch_up(self, contact: int) -> bool:
        """释放操作 - 完全参考MaaFramework的touch_up实现"""
        if not self._available:
            return False
        
        # 确保窗口在前台
        self.ensure_foreground()
        
        self.logger.info(f"touch_up: contact={contact}")
        
        # 创建INPUT结构
        input_struct = self.INPUT()
        input_struct.type = self.INPUT_MOUSE
        
        # 根据contact选择释放类型 - 与MaaFramework一致
        if contact == 0:
            input_struct.mi.dwFlags = self.MOUSEEVENTF_LEFTUP
        elif contact == 1:
            input_struct.mi.dwFlags = self.MOUSEEVENTF_RIGHTUP
        elif contact == 2:
            input_struct.mi.dwFlags = self.MOUSEEVENTF_MIDDLEUP
        else:
            self.logger.error(f"不支持的contact值: {contact}")
            return False
        
        # 发送输入
        result = ctypes.windll.user32.SendInput(1, ctypes.byref(input_struct), ctypes.sizeof(self.INPUT))
        
        if result != 1:
            self.logger.error(f"SendInput失败: {result}")
            return False
        
        return True
    
    def click(self, x: int, y: int, **kwargs) -> bool:
        """完整的点击操作 - 组合touch_down和touch_up"""
        contact = kwargs.get('contact', 0)  # 默认左键
        hold_time = kwargs.get('hold_time', 0.01)  # 按住时间
        
        try:
            print("真正的Seize模式点击")
            
            # 执行按下
            if not self.touch_down(contact, x, y):
                return False
            
            # 按住一小段时间
            time.sleep(hold_time)
            
            # 执行释放
            if not self.touch_up(contact):
                return False
            
            return True
            
        except Exception as e:
            self.logger.error(f"Seize模式点击失败: {e}")
            return False
    
    def move_to(self, x: int, y: int, duration: float = 0.1) -> bool:
        """移动到指定位置"""
        if not self._available:
            return False
        
        # 确保窗口在前台
        self.ensure_foreground()
        
        # 直接使用屏幕绝对坐标
        ctypes.windll.user32.SetCursorPos(x, y)
        
        return True


# 新增：指针/触摸注入控制器（Windows 10+/8+）
class TouchInjectionInputController(BaseInputController):
    """Windows 指针/触摸注入控制器
    - mode 可选：
      - 'synthetic_touch' (默认)：Windows 10+ CreateSyntheticPointerDevice + InjectSyntheticPointerInput (PT_TOUCH)
      - 'legacy_touch'：Windows 8+ InitializeTouchInjection + InjectTouchInput
      - 'synthetic_mouse'：预留（当前未实现，记录日志并返回 False）
    """
    def __init__(self, mode: str = "synthetic_touch"):
        self.logger = logging.getLogger(f"{__name__}.TouchInjectionInputController")
        self.mode = mode
        self._available = (sys.platform == "win32")
        self._initialized = False
        self._synthetic_handle = None
        self._legacy_initialized = False

        # Windows 相关定义
        if not self._available:
            self.logger.warning("当前非 Windows 平台，触摸/指针注入不可用")
            return

        try:
            self.user32 = ctypes.windll.user32
            self.kernel32 = ctypes.windll.kernel32
            from ctypes import wintypes

            # 常量定义
            self.PT_POINTER = 1
            self.PT_TOUCH = 2
            self.PT_PEN = 3
            self.PT_MOUSE = 4

            self.POINTER_FLAG_NONE = 0x00000000
            self.POINTER_FLAG_NEW = 0x00000001
            self.POINTER_FLAG_INRANGE = 0x00000010
            self.POINTER_FLAG_INCONTACT = 0x00000020
            self.POINTER_FLAG_FIRSTBUTTON = 0x00000040
            self.POINTER_FLAG_SECONDBUTTON = 0x00000080
            self.POINTER_FLAG_PRIMARY = 0x00002000
            self.POINTER_FLAG_DOWN = 0x00000004
            self.POINTER_FLAG_UPDATE = 0x00000002
            self.POINTER_FLAG_UP = 0x00000008

            # 屏幕尺寸指标（GetSystemMetrics）
            self.SM_CXSCREEN = 0
            self.SM_CYSCREEN = 1

            self.TOUCH_MASK_NONE = 0x0000
            self.TOUCH_MASK_CONTACTAREA = 0x0001
            self.TOUCH_MASK_ORIENTATION = 0x0002
            self.TOUCH_MASK_PRESSURE = 0x0004

            self.POINTER_FEEDBACK_DEFAULT = 0x00000001
            self.POINTER_FEEDBACK_INDIRECT = 0x00000002
            self.POINTER_FEEDBACK_NONE = 0x00000003
            # Legacy Touch 仅支持以下两种可视化反馈常量
            self.TOUCH_FEEDBACK_DEFAULT = 0x00000001
            self.TOUCH_FEEDBACK_INDIRECT = 0x00000002

            # 结构体定义
            class POINTER_INFO(ctypes.Structure):
                _fields_ = [
                    ("pointerType", wintypes.UINT),
                    ("pointerId", wintypes.UINT),
                    ("frameId", wintypes.UINT),
                    ("pointerFlags", wintypes.DWORD),
                    ("sourceDevice", wintypes.HANDLE),
                    ("hwndTarget", wintypes.HWND),
                    ("ptPixelLocation", wintypes.POINT),
                    ("ptHimetricLocation", wintypes.POINT),
                    ("ptPixelLocationRaw", wintypes.POINT),
                    ("ptHimetricLocationRaw", wintypes.POINT),
                    ("dwTime", wintypes.DWORD),
                    ("historyCount", wintypes.UINT),
                    ("inputData", ctypes.c_int),
                    ("dwKeyStates", wintypes.DWORD),
                    ("PerformanceCount", ctypes.c_ulonglong),
                    ("ButtonChangeType", wintypes.DWORD),
                ]

            class POINTER_TOUCH_INFO(ctypes.Structure):
                _fields_ = [
                    ("pointerInfo", POINTER_INFO),
                    ("touchFlags", wintypes.DWORD),
                    ("touchMask", wintypes.DWORD),
                    ("rcContact", wintypes.RECT),
                    ("rcContactRaw", wintypes.RECT),
                    ("orientation", wintypes.UINT),
                    ("pressure", wintypes.UINT),
                ]

            # 通用 POINTER_TYPE_INFO（联合体，支持 TOUCH/MOUSE）
            class _POINTER_TYPE_INFO_UNION(ctypes.Union):
                _fields_ = [
                    ("touchInfo", POINTER_TOUCH_INFO),
                    ("mouseInfo", POINTER_INFO),
                ]

            class POINTER_TYPE_INFO(ctypes.Structure):
                _fields_ = [
                    ("type", wintypes.UINT),
                    ("u", _POINTER_TYPE_INFO_UNION),
                ]

            self.POINTER_INFO = POINTER_INFO
            self.POINTER_TOUCH_INFO = POINTER_TOUCH_INFO
            self.POINTER_TYPE_INFO = POINTER_TYPE_INFO

            # 函数签名
            # Windows 10+ Synthetic Pointer
            try:
                self.CreateSyntheticPointerDevice = self.user32.CreateSyntheticPointerDevice
                self.CreateSyntheticPointerDevice.restype = ctypes.c_void_p
                self.CreateSyntheticPointerDevice.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.DWORD]

                self.InjectSyntheticPointerInput = self.user32.InjectSyntheticPointerInput
                self.InjectSyntheticPointerInput.restype = wintypes.BOOL
                # 使用通用 POINTER_TYPE_INFO（包含联合体）
                self.InjectSyntheticPointerInput.argtypes = [ctypes.c_void_p, ctypes.POINTER(self.POINTER_TYPE_INFO), wintypes.UINT]

                self.DestroySyntheticPointerDevice = self.user32.DestroySyntheticPointerDevice
                self.DestroySyntheticPointerDevice.restype = None
                self.DestroySyntheticPointerDevice.argtypes = [ctypes.c_void_p]

                self._synthetic_supported = True
            except Exception as e:
                self._synthetic_supported = False
                self.logger.debug(f"Synthetic Pointer API 不可用: {e}")

            # Windows 8+ Legacy Touch Injection
            try:
                self.InitializeTouchInjection = self.user32.InitializeTouchInjection
                self.InitializeTouchInjection.restype = wintypes.BOOL
                self.InitializeTouchInjection.argtypes = [wintypes.UINT, wintypes.DWORD]

                self.InjectTouchInput = self.user32.InjectTouchInput
                self.InjectTouchInput.restype = wintypes.BOOL
                self.InjectTouchInput.argtypes = [wintypes.UINT, ctypes.POINTER(self.POINTER_TOUCH_INFO)]

                # 额外：WindowFromPoint 用于确定目标窗口
                self.WindowFromPoint = self.user32.WindowFromPoint
                self.WindowFromPoint.restype = wintypes.HWND
                self.WindowFromPoint.argtypes = [wintypes.POINT]
                # 取得最顶层窗口以提高兼容性
                self.GetAncestor = self.user32.GetAncestor
                self.GetAncestor.restype = wintypes.HWND
                self.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
                self.GA_ROOT = 2  # 最顶层窗口

                self._legacy_supported = True
            except Exception as e:
                self._legacy_supported = False
                self.logger.debug(f"Legacy Touch Injection API 不可用: {e}")

            self._initialized = True
        except Exception as e:
            self._available = False
            self.logger.error(f"初始化 TouchInjection 失败: {e}")

    def cleanup(self) -> None:
        """销毁合成指针设备并复位 legacy 初始化标志"""
        try:
            if getattr(self, "_synthetic_handle", None):
                try:
                    self.DestroySyntheticPointerDevice(self._synthetic_handle)
                except Exception:
                    pass
                self._synthetic_handle = None
        except Exception:
            pass
        # 复位 legacy 初始化标志，下一次重新 InitializeTouchInjection
        self._legacy_initialized = False

    def _ensure_synthetic_device(self, pointer_type: int) -> bool:
        if not self._initialized or not self._synthetic_supported:
            return False
        if self._synthetic_handle is not None:
            return True
        try:
            # 尝试 DEFAULT 模式
            try:
                self.kernel32.SetLastError(0)
            except Exception:
                pass
            self._synthetic_handle = self.CreateSyntheticPointerDevice(pointer_type, 1, self.POINTER_FEEDBACK_DEFAULT)
            if not self._synthetic_handle:
                err1 = 0
                try:
                    err1 = self.kernel32.GetLastError()
                except Exception:
                    pass
                self.logger.error(f"CreateSyntheticPointerDevice 失败 (feedback=DEFAULT), GetLastError={err1}")
                # 尝试 INDIRECT 模式
                try:
                    self.kernel32.SetLastError(0)
                except Exception:
                    pass
                self._synthetic_handle = self.CreateSyntheticPointerDevice(pointer_type, 1, self.POINTER_FEEDBACK_INDIRECT)
                if not self._synthetic_handle:
                    err2 = 0
                    try:
                        err2 = self.kernel32.GetLastError()
                    except Exception:
                        pass
                    self.logger.error(f"CreateSyntheticPointerDevice 失败 (feedback=INDIRECT), GetLastError={err2}")
                    # 最后尝试 NONE 模式
                    try:
                        self.kernel32.SetLastError(0)
                    except Exception:
                        pass
                    self._synthetic_handle = self.CreateSyntheticPointerDevice(pointer_type, 1, self.POINTER_FEEDBACK_NONE)
                    if not self._synthetic_handle:
                        err3 = 0
                        try:
                            err3 = self.kernel32.GetLastError()
                        except Exception:
                            pass
                        self.logger.error(f"CreateSyntheticPointerDevice 失败 (feedback=NONE), GetLastError={err3}")
                        return False
            return True
        except Exception as e:
            self.logger.error(f"创建合成指针设备失败: {e}")
            return False

    def _get_virtual_screen(self) -> Tuple[int, int, int, int]:
        try:
            SM_XVIRTUALSCREEN = 76
            SM_YVIRTUALSCREEN = 77
            SM_CXVIRTUALSCREEN = 78
            SM_CYVIRTUALSCREEN = 79
            vx = int(self.user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
            vy = int(self.user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
            vw = int(self.user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
            vh = int(self.user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
            if vw <= 0 or vh <= 0:
                return (0, 0, 1920, 1080)
            return (vx, vy, vw, vh)
        except Exception:
            return (0, 0, 1920, 1080)

    def _get_screen_size(self) -> Tuple[int, int]:
        # 保持兼容的辅助方法
        vx, vy, vw, vh = self._get_virtual_screen()
        return (vw, vh)

    def _clamp_xy(self, x: int, y: int) -> Tuple[int, int]:
        vx, vy, vw, vh = self._get_virtual_screen()
        cx = max(vx, min(vx + vw - 1, int(x)))
        cy = max(vy, min(vy + vh - 1, int(y)))
        return cx, cy

    def _build_touch_info(self, x: int, y: int, flags: int):
        from ctypes import wintypes
        # 坐标裁剪
        cx, cy = self._clamp_xy(x, y)
        w, h = self._get_screen_size()

        ti = self.POINTER_TYPE_INFO()
        ti.type = self.PT_TOUCH
        # 填充 POINTER_INFO
        pi = self.POINTER_INFO()
        pi.pointerType = self.PT_TOUCH
        pi.pointerId = 1
        pi.frameId = 0
        pi.pointerFlags = flags | self.POINTER_FLAG_PRIMARY
        pi.sourceDevice = None
        pi.hwndTarget = None
        pi.ptPixelLocation = wintypes.POINT(cx, cy)
        pi.ptHimetricLocation = wintypes.POINT(0, 0)
        pi.ptPixelLocationRaw = wintypes.POINT(cx, cy)
        pi.ptHimetricLocationRaw = wintypes.POINT(0, 0)
        pi.dwTime = 0
        pi.historyCount = 0
        pi.inputData = 0
        pi.dwKeyStates = 0
        pi.PerformanceCount = 0
        pi.ButtonChangeType = 0
        # 掩码与接触区域（裁剪到屏幕内）
        touch = self.POINTER_TOUCH_INFO()
        touch.pointerInfo = pi
        touch.touchFlags = 0
        touch.touchMask = (self.TOUCH_MASK_CONTACTAREA | self.TOUCH_MASK_PRESSURE | self.TOUCH_MASK_ORIENTATION)
        half = 8
        l = max(0, cx - half)
        t = max(0, cy - half)
        # 采用右下开区间，避免零宽高与边界问题
        r = min(w, cx + half + 1)
        b = min(h, cy + half + 1)
        touch.rcContact = wintypes.RECT(l, t, r, b)
        touch.rcContactRaw = wintypes.RECT(l, t, r, b)
        touch.orientation = 90
        touch.pressure = 32000
        ti.u.touchInfo = touch
        return ti

    def _synthetic_touch_click(self, x: int, y: int, hold_time: float) -> bool:
        if not self._ensure_synthetic_device(self.PT_TOUCH):
            return False
        # DOWN → UPDATE → UP
        seq = [
            self.POINTER_FLAG_INRANGE | self.POINTER_FLAG_INCONTACT | self.POINTER_FLAG_DOWN,
            self.POINTER_FLAG_INRANGE | self.POINTER_FLAG_INCONTACT | self.POINTER_FLAG_UPDATE,
            self.POINTER_FLAG_UP,
        ]
        try:
            # DOWN
            ti = self._build_touch_info(x, y, seq[0])
            try:
                self.kernel32.SetLastError(0)
            except Exception:
                pass
            if not self.InjectSyntheticPointerInput(self._synthetic_handle, ctypes.byref(ti), 1):
                err = 0
                try:
                    err = self.kernel32.GetLastError()
                except Exception:
                    pass
                self.logger.error(f"InjectSyntheticPointerInput(DOWN) 失败, GetLastError={err}")
                return False
            # HOLD（UPDATE 可选）
            if hold_time and hold_time > 0:
                time.sleep(min(hold_time, 0.2))
                ti = self._build_touch_info(x, y, seq[1])
                self.InjectSyntheticPointerInput(self._synthetic_handle, ctypes.byref(ti), 1)
            # UP
            ti = self._build_touch_info(x, y, seq[2])
            try:
                self.kernel32.SetLastError(0)
            except Exception:
                pass
            if not self.InjectSyntheticPointerInput(self._synthetic_handle, ctypes.byref(ti), 1):
                err = 0
                try:
                    err = self.kernel32.GetLastError()
                except Exception:
                    pass
                self.logger.error(f"InjectSyntheticPointerInput(UP) 失败, GetLastError={err}")
                return False
            return True
        except Exception as e:
            self.logger.error(f"Synthetic Touch 注入失败: {e}")
            return False

    def _ensure_legacy_initialized(self) -> bool:
        if not self._initialized or not self._legacy_supported:
            return False
        if self._legacy_initialized:
            return True
        try:
            try:
                self.kernel32.SetLastError(0)
            except Exception:
                pass
            if not self.InitializeTouchInjection(1, self.TOUCH_FEEDBACK_DEFAULT):
                err1 = 0
                try:
                    err1 = self.kernel32.GetLastError()
                except Exception:
                    pass
                self.logger.error(f"InitializeTouchInjection 失败 (feedback=DEFAULT), GetLastError={err1}")
                # 再尝试 NONE
                try:
                    self.kernel32.SetLastError(0)
                except Exception:
                    pass
                if not self.InitializeTouchInjection(1, self.TOUCH_FEEDBACK_INDIRECT):
                    err2 = 0
                    try:
                        err2 = self.kernel32.GetLastError()
                    except Exception:
                        pass
                    self.logger.error(f"InitializeTouchInjection 失败 (feedback=NONE), GetLastError={err2}")
                    return False
            self._legacy_initialized = True
            return True
        except Exception as e:
            self.logger.error(f"InitializeTouchInjection 异常: {e}")
            return False

    def _legacy_touch_click(self, x: int, y: int, hold_time: float) -> bool:
        if not self._ensure_legacy_initialized():
            return False
        try:
            from ctypes import wintypes
            # 坐标与接触区域（右下开区间）
            vx, vy, vw, vh = self._get_virtual_screen()
            cx, cy = self._clamp_xy(x, y)
            half = 6  # 稍大接触半径，提升兼容性
            l = max(vx, cx - half)
            t = max(vy, cy - half)
            # 右下开区间，确保宽高>0
            r = min(vx + vw, cx + half + 1)
            b = min(vy + vh, cy + half + 1)

            def build_touch_info(mask_flags: int, set_pressure: bool, set_orientation: bool, flags: int):
                ti = self.POINTER_TOUCH_INFO()
                # 结构体全量清零，避免未赋值字段引发 87
                ctypes.memset(ctypes.byref(ti), 0, ctypes.sizeof(self.POINTER_TOUCH_INFO))
                # 明确设置 pointerInfo
                pi = self.POINTER_INFO()
                pi.pointerType = self.PT_TOUCH
                pi.pointerId = 0
                pi.pointerFlags = flags | self.POINTER_FLAG_PRIMARY
                pi.sourceDevice = None
                # 目标窗口句柄（可为空）
                hwnd_target = None
                try:
                    hwnd = self.WindowFromPoint(wintypes.POINT(cx, cy))
                    if hwnd:
                        try:
                            hwnd = self.GetAncestor(hwnd, self.GA_ROOT)
                        except Exception:
                            pass
                        hwnd_target = hwnd
                except Exception:
                    hwnd_target = None
                # hwndTarget 应由系统根据坐标路由，显式指定可能导致 87
                pi.hwndTarget = None
                pi.ptPixelLocation = wintypes.POINT(cx, cy)
                pi.ptHimetricLocation = wintypes.POINT(0, 0)
                pi.ptPixelLocationRaw = wintypes.POINT(cx, cy)
                pi.ptHimetricLocationRaw = wintypes.POINT(0, 0)
                pi.dwTime = 0
                pi.historyCount = 0
                pi.inputData = 0
                pi.dwKeyStates = 0
                pi.PerformanceCount = 0
                pi.ButtonChangeType = 0
                ti.pointerInfo = pi

                ti.touchFlags = 0
                ti.touchMask = mask_flags
                ti.rcContact = wintypes.RECT(l, t, r, b)
                ti.rcContactRaw = wintypes.RECT(l, t, r, b)
                if set_orientation:
                    ti.orientation = 90
                if set_pressure:
                    ti.pressure = 512
                return ti

            # 注入顺序：DOWN（最多三次降级尝试） → UPDATE（可选） → UP
            down_flags = (self.POINTER_FLAG_DOWN | self.POINTER_FLAG_INRANGE | self.POINTER_FLAG_INCONTACT)
            attempts = [
                (self.TOUCH_MASK_CONTACTAREA, False, False),
                (self.TOUCH_MASK_CONTACTAREA | self.TOUCH_MASK_PRESSURE, True, False),
                (self.TOUCH_MASK_CONTACTAREA | self.TOUCH_MASK_PRESSURE | self.TOUCH_MASK_ORIENTATION, True, True),
            ]
            injected = False
            last_err = 0
            for mask_flags, use_pressure, use_orientation in attempts:
                ti = build_touch_info(mask_flags, use_pressure, use_orientation, down_flags)
                try:
                    self.kernel32.SetLastError(0)
                except Exception:
                    pass
                arr = (self.POINTER_TOUCH_INFO * 1)()
                arr[0] = ti
                if self.InjectTouchInput(1, ctypes.byref(arr[0])):
                    injected = True
                    break
                else:
                    try:
                        last_err = self.kernel32.GetLastError()
                    except Exception:
                        last_err = 0
                    self.logger.error(f"InjectTouchInput(DOWN) 失败, mask=0x{mask_flags:X}, pressure={use_pressure}, orient={use_orientation}, GetLastError={last_err}")
                    if last_err != 87:
                        # 非无效参数，没必要继续降级
                        break
            if not injected:
                return False

            # UPDATE（保持）
            if hold_time and hold_time > 0:
                time.sleep(min(hold_time, 0.2))
                ti_update = build_touch_info(self.TOUCH_MASK_CONTACTAREA, False, False, self.POINTER_FLAG_UPDATE | self.POINTER_FLAG_INRANGE | self.POINTER_FLAG_INCONTACT)
                arr_u = (self.POINTER_TOUCH_INFO * 1)()
                arr_u[0] = ti_update
                self.InjectTouchInput(1, ctypes.byref(arr_u[0]))

            # UP
            ti_up = build_touch_info(self.TOUCH_MASK_CONTACTAREA, False, False, self.POINTER_FLAG_UP)
            try:
                self.kernel32.SetLastError(0)
            except Exception:
                pass
            arr_up = (self.POINTER_TOUCH_INFO * 1)()
            arr_up[0] = ti_up
            if not self.InjectTouchInput(1, ctypes.byref(arr_up[0])):
                err = 0
                try:
                    err = self.kernel32.GetLastError()
                except Exception:
                    pass
                self.logger.error(f"InjectTouchInput(UP) 失败, GetLastError={err}")
                return False
            return True
        except Exception as e:
            self.logger.error(f"Legacy Touch 注入失败: {e}")
            return False

    def click(self, x: int, y: int, hold_time: float = 0.02, post_delay: float = None, **kwargs) -> bool:
        if not self._available or not self._initialized:
            return False
        mode = kwargs.get("touch_mode", self.mode)
        success = False
        if mode == "synthetic_touch":
            success = self._synthetic_touch_click(x, y, hold_time)
        elif mode == "legacy_touch":
            success = self._legacy_touch_click(x, y, hold_time)
        elif mode == "synthetic_mouse":
            success = self._synthetic_mouse_click(x, y, hold_time)
        else:
            self.logger.warning(f"未知 touch_mode: {mode}")
            success = False

        if success and post_delay is not None:
            time.sleep(max(0.0, post_delay))
        return success

    def move_to(self, x: int, y: int, duration: float = 0.0) -> bool:
        # 触摸注入没有“悬停”语义，这里不执行任何注入，仅返回 True
        # 如需拖动，请在上层使用按下/移动/抬起的组合
        return True

    def _build_mouse_info(self, x: int, y: int, flags: int):
        from ctypes import wintypes
        cx, cy = self._clamp_xy(x, y)
        ti = self.POINTER_TYPE_INFO()
        ti.type = self.PT_MOUSE
        pi = self.POINTER_INFO()
        pi.pointerType = self.PT_MOUSE
        pi.pointerId = 1
        pi.frameId = 0
        pi.pointerFlags = flags | self.POINTER_FLAG_PRIMARY
        pi.sourceDevice = None
        pi.hwndTarget = None
        pi.ptPixelLocation = wintypes.POINT(cx, cy)
        pi.ptHimetricLocation = wintypes.POINT(0, 0)
        pi.ptPixelLocationRaw = wintypes.POINT(cx, cy)
        pi.ptHimetricLocationRaw = wintypes.POINT(0, 0)
        pi.dwTime = 0
        pi.historyCount = 0
        pi.inputData = 0
        pi.dwKeyStates = 0
        pi.PerformanceCount = 0
        pi.ButtonChangeType = 0
        ti.u.mouseInfo = pi
        return ti

    def _synthetic_mouse_click(self, x: int, y: int, hold_time: float) -> bool:
        # 使用合成鼠标（PT_MOUSE）模拟左键点击
        if not self._ensure_synthetic_device(self.PT_MOUSE):
            return False
        seq = [
            self.POINTER_FLAG_DOWN | self.POINTER_FLAG_FIRSTBUTTON | self.POINTER_FLAG_INRANGE,
            self.POINTER_FLAG_UPDATE | self.POINTER_FLAG_FIRSTBUTTON | self.POINTER_FLAG_INRANGE,
            self.POINTER_FLAG_UP,
        ]
        try:
            ti = self._build_mouse_info(x, y, seq[0])
            try:
                self.kernel32.SetLastError(0)
            except Exception:
                pass
            if not self.InjectSyntheticPointerInput(self._synthetic_handle, ctypes.byref(ti), 1):
                err = 0
                try:
                    err = self.kernel32.GetLastError()
                except Exception:
                    pass
                self.logger.error(f"InjectSyntheticPointerInput(Mouse DOWN) 失败, GetLastError={err}")
                return False
            if hold_time and hold_time > 0:
                time.sleep(min(hold_time, 0.2))
                ti = self._build_mouse_info(x, y, seq[1])
                self.InjectSyntheticPointerInput(self._synthetic_handle, ctypes.byref(ti), 1)
            ti = self._build_mouse_info(x, y, seq[2])
            try:
                self.kernel32.SetLastError(0)
            except Exception:
                pass
            if not self.InjectSyntheticPointerInput(self._synthetic_handle, ctypes.byref(ti), 1):
                err = 0
                try:
                    err = self.kernel32.GetLastError()
                except Exception:
                    pass
                self.logger.error(f"InjectSyntheticPointerInput(Mouse UP) 失败, GetLastError={err}")
                return False
            return True
        except Exception as e:
            self.logger.error(f"Synthetic Mouse 注入失败: {e}")
            return False


class ImageMatcherEngine:
    """图像匹配引擎 - 参考 MaaFramework 的视觉识别模块"""
    
    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.ImageMatcherEngine")
        self.template_cache: Dict[str, np.ndarray] = {}
        self._cache_lock = threading.Lock()
        
        # 匹配参数优化
        self.default_scales = np.linspace(0.7, 1.3, 25)
        self.feature_detector = None
        
        # 初始化特征检测器
        try:
            self.feature_detector = cv2.SIFT_create()
        except:
            try:
                self.feature_detector = cv2.ORB_create()
            except:
                self.logger.warning("无法创建特征检测器")
    
    def load_template(self, template_path: str) -> Optional[np.ndarray]:
        """线程安全的模板加载"""
        with self._cache_lock:
            if template_path in self.template_cache:
                return self.template_cache[template_path]
            
            try:
                template = cv2.imread(template_path)
                if template is not None:
                    self.template_cache[template_path] = template
                    self.logger.debug(f"加载模板: {template_path}")
                else:
                    self.logger.error(f"无法加载模板: {template_path}")
                return template
            except Exception as e:
                self.logger.error(f"加载模板异常: {e}")
                return None
    
    def match_template_enhanced(self, 
                              img: np.ndarray, 
                              template: np.ndarray,
                              threshold: float = 0.85,
                              method: int = cv2.TM_CCOEFF_NORMED,
                              use_mask: bool = False) -> Optional[Tuple[int, int, float]]:
        """增强的模板匹配"""
        if img is None or template is None:
            return None
        
        try:
            # 预处理 - 减少噪声影响
            img_processed = self._preprocess_image(img)
            template_processed = self._preprocess_image(template)
            
            # 创建掩码（如果需要）
            mask = None
            if use_mask:
                mask = self._create_template_mask(template_processed)
            
            # 执行匹配
            if mask is not None:
                result = cv2.matchTemplate(img_processed, template_processed, method, mask=mask)
            else:
                result = cv2.matchTemplate(img_processed, template_processed, method)
            
            min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)
            
            if method in [cv2.TM_SQDIFF, cv2.TM_SQDIFF_NORMED]:
                confidence = 1 - min_val
                location = min_loc
            else:
                confidence = max_val
                location = max_loc
            
            if confidence >= threshold:
                th, tw = template_processed.shape
                center_x = location[0] + tw // 2
                center_y = location[1] + th // 2
                return (center_x, center_y, confidence)
                
        except Exception as e:
            self.logger.error(f"增强模板匹配异常: {e}")
        
        return None
    
    def _preprocess_image(self, img: np.ndarray) -> np.ndarray:
        """图像预处理"""
        if len(img.shape) == 3:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        else:
            gray = img
        
        # 应用轻微的高斯模糊减少噪声
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)
        return blurred
    
    def _create_template_mask(self, template: np.ndarray) -> Optional[np.ndarray]:
        """创建模板掩码"""
        try:
            # 简单的基于边缘的掩码
            edges = cv2.Canny(template, 50, 150)
            kernel = np.ones((3, 3), np.uint8)
            mask = cv2.dilate(edges, kernel, iterations=1)
            return mask
        except:
            return None
    
    def match_feature_based(self, img: np.ndarray, template: np.ndarray, 
                           threshold: float = 0.7) -> Optional[Tuple[int, int, float]]:
        """基于特征的匹配 - 更鲁棒"""
        if self.feature_detector is None or img is None or template is None:
            return None
        
        try:
            # 预处理
            img_gray = self._preprocess_image(img)
            template_gray = self._preprocess_image(template)
            
            # 检测特征点
            kp1, des1 = self.feature_detector.detectAndCompute(template_gray, None)
            kp2, des2 = self.feature_detector.detectAndCompute(img_gray, None)
            
            if des1 is None or des2 is None or len(des1) < 4 or len(des2) < 4:
                return None
            
            # 特征匹配
            if hasattr(cv2, 'NORM_HAMMING') and 'ORB' in str(type(self.feature_detector)):
                matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
            else:
                matcher = cv2.BFMatcher(cv2.NORM_L2, crossCheck=True)
            
            matches = matcher.match(des1, des2)
            
            if len(matches) < 4:
                return None
            
            # 按距离排序
            matches = sorted(matches, key=lambda x: x.distance)
            
            # 计算匹配质量
            good_matches = [m for m in matches if m.distance < 0.7 * matches[-1].distance]
            
            if len(good_matches) < 4:
                return None
            
            # 计算变换矩阵
            src_pts = np.float32([kp1[m.queryIdx].pt for m in good_matches]).reshape(-1, 1, 2)
            dst_pts = np.float32([kp2[m.trainIdx].pt for m in good_matches]).reshape(-1, 1, 2)
            
            H, mask = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 5.0)
            
            if H is None:
                return None
            
            # 计算模板中心在目标图像中的位置
            h, w = template_gray.shape
            center = np.float32([[[w/2, h/2]]])
            transformed_center = cv2.perspectiveTransform(center, H)
            
            center_x = int(transformed_center[0][0][0])
            center_y = int(transformed_center[0][0][1])
            
            # 计算置信度
            confidence = len(good_matches) / len(matches)
            
            if confidence >= threshold:
                return (center_x, center_y, confidence)
            
        except Exception as e:
            self.logger.error(f"特征匹配异常: {e}")
        
        return None


class WindowManager:
    """增强的窗口管理器"""
    
    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.WindowManager")
        self._window_cache = {}
        self._cache_timeout = 5.0  # 缓存超时时间
        
        # 在 Windows 上设置 DPI 感知
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.SetProcessDPIAware()
                # 尝试设置更高级的 DPI 感知
                try:
                    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
                except:
                    pass
            except Exception as e:
                self.logger.warning(f"设置DPI感知失败: {e}")
    
    def find_window(self, title_substr: str, use_cache: bool = True):
        """增强的窗口查找"""
        current_time = time.time()
        
        # 检查缓存
        if use_cache and title_substr in self._window_cache:
            cached_window, cache_time = self._window_cache[title_substr]
            if current_time - cache_time < self._cache_timeout:
                if self.is_window_valid(cached_window):
                    return cached_window
        
        # 查找窗口
        try:
            wins = gw.getWindowsWithTitle(title_substr)
            if wins:
                window = wins[0]
                # 更新缓存
                if use_cache:
                    self._window_cache[title_substr] = (window, current_time)
                return window
        except Exception as e:
            self.logger.error(f"查找窗口失败: {e}")
        
        return None
    
    def get_window_bbox(self, win) -> Tuple[int, int, int, int]:
        """获取窗口客户区边界框（屏幕坐标），自动处理DPI/边框"""
        try:
            # 优先使用 hwnd 获取客户区矩形
            hwnd = getattr(win, "_hWnd", None)
            if sys.platform == "win32" and hwnd:
                try:
                    import win32gui
                    # 客户区尺寸（相对客户区原点）
                    cl = win32gui.GetClientRect(hwnd)  # (0,0,w,h)
                    # 客户区原点在屏幕上的位置
                    origin = win32gui.ClientToScreen(hwnd, (0, 0))
                    left = origin[0]
                    top = origin[1]
                    right = left + (cl[2] - cl[0])
                    bottom = top + (cl[3] - cl[1])
                    return (left, top, right, bottom)
                except Exception:
                    pass
            
            # 回退：使用窗口外框矩形
            left = win.left
            top = win.top
            right = left + win.width
            bottom = top + win.height
            return (left, top, right, bottom)
        except Exception as e:
            self.logger.error(f"获取窗口边界框失败: {e}")
            return (0, 0, 0, 0)
    
    def bring_to_front(self, win):
        """增强的窗口激活"""
        try:
            if not self.is_window_valid(win):
                return False
            
            # 多步骤激活
            win.minimize()
            time.sleep(0.05)
            win.restore()
            time.sleep(0.05)
            win.activate()
            time.sleep(0.1)
            
            return True
        except Exception as e:
            self.logger.warning(f"激活窗口失败: {e}")
            return False
    
    def is_window_valid(self, win) -> bool:
        """增强的窗口有效性检查"""
        try:
            if win is None:
                return False
            
            # 检查基本属性
            if not hasattr(win, 'width') or not hasattr(win, 'height'):
                return False
            
            # 检查尺寸
            if win.width <= 0 or win.height <= 0:
                return False

            # 额外：在 Windows 上校验底层句柄是否仍然有效
            if sys.platform == "win32":
                hwnd = getattr(win, "_hWnd", None)
                if hwnd:
                    try:
                        import win32gui  # type: ignore
                        if not win32gui.IsWindow(hwnd):
                            return False
                    except Exception:
                        # 如果无法导入 pywin32，则退化为标题检查
                        pass
            
            # 检查窗口是否仍然存在
            if hasattr(win, 'title'):
                return len(win.title) > 0
            
            return True
        except:
            return False


class ScreenCapture:
    """增强的屏幕截图工具"""
    
    def __init__(self, method: ScreencapMethod = ScreencapMethod.MSS):
        self.logger = logging.getLogger(f"{__name__}.ScreenCapture")
        self.method = method
        
        # 创建截图实现
        if method == ScreencapMethod.MSS:
            self.capturer = MSSScreenCapture()
        elif method == ScreencapMethod.PYAUTOGUI:
            self.capturer = PyAutoGUIScreenCapture()
        else:
            self.capturer = MSSScreenCapture()  # 默认使用MSS
    
    def capture_region(self, bbox: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
        """截取指定区域"""
        return self.capturer.capture_region(bbox)
    
    def save_screenshot(self, img: np.ndarray, filepath: str) -> bool:
        """保存截图"""
        try:
            # 确保目录存在
            Path(filepath).parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(filepath, img)
            return True
        except Exception as e:
            self.logger.error(f"保存截图失败: {e}")
            return False


class ImageMatcher:
    """增强的图像匹配工具"""
    
    def __init__(self):
        self.logger = logging.getLogger(f"{__name__}.ImageMatcher")
        self.engine = ImageMatcherEngine()
    
    def load_template(self, template_path: str) -> Optional[np.ndarray]:
        """加载模板图像"""
        return self.engine.load_template(template_path)
    
    def clear_cache(self):
        """清空模板缓存"""
        with self.engine._cache_lock:
            self.engine.template_cache.clear()
    
    def match_template(self, 
                      img: np.ndarray, 
                      template: np.ndarray,
                      threshold: float = 0.85,
                      method: int = cv2.TM_CCOEFF_NORMED) -> Optional[Tuple[int, int, float]]:
        """单尺度模板匹配"""
        return self.engine.match_template_enhanced(img, template, threshold, method)
    
    def match_template_multiscale(self, 
                                 img: np.ndarray, 
                                 template: np.ndarray,
                                 scales: List[float] = None,
                                 threshold: float = 0.85,
                                 method: int = cv2.TM_CCOEFF_NORMED) -> Optional[Tuple[int, int, float]]:
        """多尺度模板匹配 - 优化版本"""
        if scales is None:
            scales = self.engine.default_scales
        
        if img is None or template is None:
            return None
        
        try:
            img_processed = self.engine._preprocess_image(img)
            template_processed = self.engine._preprocess_image(template)
            
            best_confidence = -1.0
            best_location = None
            best_size = None
            
            ih, iw = img_processed.shape
            
            # 并行处理多个尺度（可选优化）
            for scale in scales:
                tw = int(template_processed.shape[1] * scale)
                th = int(template_processed.shape[0] * scale)
                
                # 更严格的尺寸检查
                if tw < 10 or th < 10 or tw > iw * 0.8 or th > ih * 0.8:
                    continue
                
                # 使用更好的插值方法
                if scale < 1.0:
                    scaled_template = cv2.resize(template_processed, (tw, th), interpolation=cv2.INTER_AREA)
                else:
                    scaled_template = cv2.resize(template_processed, (tw, th), interpolation=cv2.INTER_CUBIC)
                
                # 模板匹配
                result = cv2.matchTemplate(img_processed, scaled_template, method)
                min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)
                
                if method in [cv2.TM_SQDIFF, cv2.TM_SQDIFF_NORMED]:
                    confidence = 1 - min_val
                    location = min_loc
                else:
                    confidence = max_val
                    location = max_loc
                
                if confidence > best_confidence:
                    best_confidence = confidence
                    best_location = location
                    best_size = (tw, th)
            
            if best_confidence >= threshold and best_location is not None:
                center_x = best_location[0] + best_size[0] // 2
                center_y = best_location[1] + best_size[1] // 2
                return (center_x, center_y, best_confidence)
                
        except Exception as e:
            self.logger.error(f"多尺度模板匹配异常: {e}")
        
        return None
    
    def match_feature(self, img: np.ndarray, template: np.ndarray, 
                     threshold: float = 0.7) -> Optional[Tuple[int, int, float]]:
        """特征匹配"""
        return self.engine.match_feature_based(img, template, threshold)


class MouseController:
    """增强的鼠标控制器"""
    
    def __init__(self, method: InputMethod = InputMethod.PYAUTOGUI, hwnd: Optional[int] = None, options: Dict[str, Any] = None):
        self.logger = logging.getLogger(f"{__name__}.MouseController")
        self.method = method
        self.options = options or {}
        
        # 创建输入控制器
        if method == InputMethod.PYAUTOGUI:
            self.controller = PyAutoGUIInputController()
        elif method == InputMethod.PYDIRECTINPUT:
            self.controller = PyDirectInputController()
        elif method == InputMethod.WIN32_MESSAGE:
            self.controller = Win32InputController(hwnd)
        elif method == InputMethod.WIN32_SEIZE:
            self.controller = Win32SeizeController(hwnd)
        elif method == InputMethod.TOUCH_INJECTION:
            # 默认模式可由配置覆盖：synthetic_touch | synthetic_mouse | legacy_touch
            default_mode = self.options.get("touch_mode", "synthetic_touch")
            self.controller = TouchInjectionInputController(mode=default_mode)
        else:
            self.controller = PyAutoGUIInputController()
        
        # 添加点击历史记录用于分析
        self._click_history = []
        self._max_history = 100
    
    def screen_to_absolute(self, bbox: Tuple[int, int, int, int], x: int, y: int) -> Tuple[int, int]:
        """将相对坐标转换为绝对坐标"""
        left, top, _, _ = bbox
        return left + x, top + y
    
    def click(self, x: int, y: int, **kwargs) -> bool:
        """执行点击操作"""
        # 记录点击历史
        click_info = {
            'time': time.time(),
            'position': (x, y),
            'method': self.method.value
        }
        self._click_history.append(click_info)
        
        # 保持历史记录在合理范围内
        if len(self._click_history) > self._max_history:
            self._click_history = self._click_history[-self._max_history:]
        
        return self.controller.click(x, y, **kwargs)
    
    def click_relative(self, bbox: Tuple[int, int, int, int], x: int, y: int, **kwargs) -> bool:
        """点击相对坐标"""
        abs_x, abs_y = self.screen_to_absolute(bbox, x, y)
        return self.click(abs_x, abs_y, **kwargs)
    
    def get_click_statistics(self) -> Dict[str, Any]:
        """获取点击统计信息"""
        if not self._click_history:
            return {}
        
        recent_clicks = [c for c in self._click_history if time.time() - c['time'] < 60]
        
        return {
            'total_clicks': len(self._click_history),
            'recent_clicks': len(recent_clicks),
            'click_rate': len(recent_clicks) / 60.0 if recent_clicks else 0,
            'last_click_time': self._click_history[-1]['time'] if self._click_history else 0
        }

    def cleanup(self) -> None:
        """清理当前控制器内部状态"""
        try:
            ctrl = getattr(self, 'controller', None)
            if ctrl and hasattr(ctrl, 'cleanup'):
                ctrl.cleanup()
        except Exception:
            pass


class GameAutomationTool:
    """增强的游戏自动化工具主类"""
    
    def __init__(self, window_title: str, 
                 input_method: InputMethod = InputMethod.PYDIRECTINPUT,
                 screencap_method: ScreencapMethod = ScreencapMethod.MSS,
                 input_options: Dict[str, Any] = None):
        self.window_title = window_title
        self.input_method = input_method
        self.screencap_method = screencap_method
        self.input_options = input_options or {}
        
        # 初始化组件
        self.window_manager = WindowManager()
        self.screen_capture = ScreenCapture(screencap_method)
        self.image_matcher = ImageMatcher()
        
        # 鼠标控制器需要窗口句柄（如果使用Win32模式）
        hwnd = None
        if input_method in [InputMethod.WIN32_MESSAGE, InputMethod.WIN32_SEIZE]:
            window = self.window_manager.find_window(window_title)
            if window and sys.platform == "win32":
                hwnd = getattr(window, "_hWnd", None)
                if hwnd is None:
                    try:
                        import win32gui
                        hwnd = win32gui.FindWindow(None, window.title)
                    except:
                        pass
        
        self.mouse_controller = MouseController(input_method, hwnd, options=self.input_options)
        self.logger = logging.getLogger(f"{__name__}.GameAutomationTool")
        
        # 当前窗口缓存
        self._current_window = None
        self._last_window_check = 0
        self._window_check_interval = 1.0
        
        # 性能监控
        self._performance_stats = {
            'screenshot_times': [],
            'match_times': [],
            'click_times': []
        }
        # 调试开关与目录
        self.debug_enabled = False
        self.debug_dir = Path("screenshots") / "debug"
    
    def _get_current_window(self):
        """获取当前窗口（带缓存）"""
        current_time = time.time()
        if (self._current_window is None or 
            current_time - self._last_window_check > self._window_check_interval or
            not self.window_manager.is_window_valid(self._current_window)):
            
            self._current_window = self.window_manager.find_window(self.window_title)
            self._last_window_check = current_time
        
        return self._current_window
    
    def _refresh_hwnd_for_win32(self, window) -> Optional[int]:
        """刷新 Win32 控制器的 hwnd，并返回最新句柄（无效则返回 None）"""
        try:
            if not window or sys.platform != "win32":
                return None
            hwnd = getattr(window, "_hWnd", None)
            if hwnd is None:
                try:
                    import win32gui  # type: ignore
                    hwnd = win32gui.FindWindow(None, window.title)
                except Exception:
                    hwnd = None
            # 校验句柄有效性
            try:
                import win32gui  # type: ignore
                if hwnd and not win32gui.IsWindow(hwnd):
                    hwnd = None
            except Exception:
                pass
            # 更新控制器
            if self.input_method in [InputMethod.WIN32_MESSAGE, InputMethod.WIN32_SEIZE]:
                ctrl = getattr(self.mouse_controller, "controller", None)
                if ctrl and hasattr(ctrl, "update_hwnd"):
                    ctrl.update_hwnd(hwnd)
            return hwnd
        except Exception:
            return None

    def get_screenshot(self) -> Optional[Tuple[np.ndarray, Tuple[int, int, int, int]]]:
        """获取当前窗口截图"""
        start_time = time.time()
        
        window = self._get_current_window()
        if not window:
            self.logger.warning(f"未找到窗口: {self.window_title}")
            return None
        
        # 点击/截图前尽量激活窗口（统一处理）
        try:
            self.window_manager.bring_to_front(window)
            # 在截图前刷新 Win32 控制器句柄，并仅在句柄有效时进行前台激活
            hwnd_refreshed = None
            if self.input_method in [InputMethod.WIN32_MESSAGE, InputMethod.WIN32_SEIZE]:
                hwnd_refreshed = self._refresh_hwnd_for_win32(window)
            if self.input_method == InputMethod.WIN32_SEIZE and hasattr(self.mouse_controller.controller, "ensure_foreground") and hwnd_refreshed:
                self.mouse_controller.controller.ensure_foreground()
            self.logger.debug(f"已尝试激活窗口: title='{getattr(window, 'title', '')}', bbox={self.window_manager.get_window_bbox(window)}")
        except Exception as e:
            self.logger.debug(f"激活窗口失败（继续尝试截图）: {e}")
        
        bbox = self.window_manager.get_window_bbox(window)
        img = self.screen_capture.capture_region(bbox)
        
        # 记录性能
        self._performance_stats['screenshot_times'].append(time.time() - start_time)
        self._performance_stats['screenshot_times'] = self._performance_stats['screenshot_times'][-50:]
        
        if img is None:
            return None
        
        return img, bbox
    
    def find_and_click(self, template_path: str, 
                      threshold: float = 0.85,
                      multiscale: bool = True,
                      scales: List[float] = None,
                      region: Optional[Tuple[float, float, float, float]] = None,
                      use_feature_match: bool = False,
                      **click_kwargs) -> bool:
        """查找模板并点击 - 增强版本"""
        screenshot_data = self.get_screenshot()
        if not screenshot_data:
            return False
        
        img, bbox = screenshot_data
        
        self.logger.debug(f"开始查找模板: path={template_path}, threshold={threshold}, region={region}, multiscale={multiscale}, feature={use_feature_match}, bbox={bbox}")
        
        # 处理区域裁剪
        search_img = img
        offset_x, offset_y = 0, 0
        
        if region:
            h, w = img.shape[:2]
            x1 = max(0, int(region[0] * w))
            y1 = max(0, int(region[1] * h))
            x2 = min(w, int(region[2] * w))
            y2 = min(h, int(region[3] * h))
            search_img = img[y1:y2, x1:x2]
            offset_x, offset_y = x1, y1
        
        # 加载模板
        template = self.image_matcher.load_template(template_path)
        if template is None:
            return False
        
        start_time = time.time()
        result = None
        
        # 尝试多种匹配方法
        if use_feature_match:
            result = self.image_matcher.match_feature(search_img, template, threshold)
        
        if result is None and multiscale:
            result = self.image_matcher.match_template_multiscale(
                search_img, template, scales=scales, threshold=threshold
            )
        
        if result is None:
            result = self.image_matcher.match_template(
                search_img, template, threshold=threshold
            )
        
        # 记录匹配性能
        self._performance_stats['match_times'].append(time.time() - start_time)
        self._performance_stats['match_times'] = self._performance_stats['match_times'][-50:]
        
        if result:
            cx, cy, confidence = result
            final_x = cx + offset_x
            final_y = cy + offset_y
            
            self.logger.info(f"找到目标 {template_path}, 匹配度: {confidence:.3f}")

            # 调试：输出识别位置截图
            if self.debug_enabled:
                try:
                    self._save_debug_recognition(img, bbox, final_x, final_y, template, template_path, confidence)
                except Exception as e:
                    self.logger.debug(f"保存调试截图失败: {e}")

            # 提取点击参数
            hold_time = click_kwargs.pop("hold_time", None)
            post_delay = click_kwargs.pop("post_delay", click_kwargs.pop("click_delay", None))

            # 点击前再次尝试激活窗口，并刷新 Win32 控制器句柄
            try:
                window = self._get_current_window()
                if window:
                    self.window_manager.bring_to_front(window)
                    # 为 Win32 系列控制器刷新最新句柄，避免使用过期 hwnd 导致 1400 错误
                    if self.input_method in [InputMethod.WIN32_MESSAGE, InputMethod.WIN32_SEIZE]:
                        hwnd = getattr(window, "_hWnd", None)
                        if hwnd is None:
                            try:
                                import win32gui  # type: ignore
                                hwnd = win32gui.FindWindow(None, window.title)
                            except Exception:
                                hwnd = None
                        ctrl = getattr(self.mouse_controller, "controller", None)
                        if ctrl and hasattr(ctrl, "update_hwnd"):
                            ctrl.update_hwnd(hwnd)
                    if self.input_method == InputMethod.WIN32_SEIZE and hasattr(self.mouse_controller.controller, "ensure_foreground"):
                        self.mouse_controller.controller.ensure_foreground()
            except Exception as e:
                self.logger.debug(f"点击前激活窗口/刷新句柄失败: {e}")
            
            self.logger.debug(f"执行点击: abs=({final_x},{final_y}), rel_bbox={bbox}, hold_time={hold_time}, post_delay={post_delay}, method={self.input_method.value}")
            
            click_start = time.time()
            # 透传 hold_time / post_delay 至控制器
            if hold_time is not None:
                click_kwargs["hold_time"] = hold_time
            if post_delay is not None:
                click_kwargs["post_delay"] = post_delay
            success = self.mouse_controller.click_relative(bbox, final_x, final_y, **click_kwargs)
            self._performance_stats['click_times'].append(time.time() - click_start)
            self._performance_stats['click_times'] = self._performance_stats['click_times'][-50:]
            
            self.logger.debug(f"点击结果: {'success' if success else 'failed'}")
            return success
        else:
            self.logger.debug(f"未找到目标: {template_path}")
            return False
    
    def find_template(self, template_path: str,
                     threshold: float = 0.85,
                     multiscale: bool = True,
                     scales: List[float] = None,
                     region: Optional[Tuple[float, float, float, float]] = None,
                     use_feature_match: bool = False) -> Optional[Tuple[int, int, float]]:
        """查找模板位置 - 增强版本"""
        screenshot_data = self.get_screenshot()
        if not screenshot_data:
            return None
        
        img, _ = screenshot_data
        
        self.logger.debug(f"开始匹配模板: path={template_path}, threshold={threshold}, region={region}, multiscale={multiscale}, feature={use_feature_match}")
        
        # 处理区域裁剪
        search_img = img
        offset_x, offset_y = 0, 0
        
        if region:
            h, w = img.shape[:2]
            x1 = max(0, int(region[0] * w))
            y1 = max(0, int(region[1] * h))
            x2 = min(w, int(region[2] * w))
            y2 = min(h, int(region[3] * h))
            search_img = img[y1:y2, x1:x2]
            offset_x, offset_y = x1, y1
        
        # 加载模板
        template = self.image_matcher.load_template(template_path)
        if template is None:
            return None
        
        # 尝试多种匹配方法
        result = None
        
        if use_feature_match:
            result = self.image_matcher.match_feature(search_img, template, threshold)
        
        if result is None and multiscale:
            result = self.image_matcher.match_template_multiscale(
                search_img, template, scales=scales, threshold=threshold
            )
        
        if result is None:
            result = self.image_matcher.match_template(
                search_img, template, threshold=threshold
            )
        
        if result:
            cx, cy, confidence = result
            return (cx + offset_x, cy + offset_y, confidence)
        
        return None
    
    def wait_for_template(self, template_path: str,
                         timeout: float = 30.0,
                         check_interval: float = 0.5,
                         threshold: float = 0.85) -> bool:
        """等待模板出现"""
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            if self.find_template(template_path, threshold=threshold):
                return True
            time.sleep(check_interval)
        
        return False
    
    def save_current_screenshot(self, filepath: str) -> bool:
        """保存当前截图"""
        screenshot_data = self.get_screenshot()
        if not screenshot_data:
            return False
        
        img, _ = screenshot_data
        return self.screen_capture.save_screenshot(img, filepath)
    
    def is_window_available(self) -> bool:
        """检查窗口是否可用"""
        window = self._get_current_window()
        return self.window_manager.is_window_valid(window)
    
    def get_performance_stats(self) -> Dict[str, Any]:
        """获取性能统计"""
        stats = {}
        
        for key, times in self._performance_stats.items():
            if times:
                stats[key] = {
                    'avg': sum(times) / len(times),
                    'min': min(times),
                    'max': max(times),
                    'count': len(times)
                }
            else:
                stats[key] = {'avg': 0, 'min': 0, 'max': 0, 'count': 0}
        
        # 添加鼠标控制器统计
        stats['mouse'] = self.mouse_controller.get_click_statistics()
        
        return stats

    def set_screencap_method(self, method: ScreencapMethod) -> bool:
        """动态切换截图方法（无需重建整个工具）"""
        try:
            if method == self.screencap_method:
                return True
            self.screencap_method = method
            self.screen_capture = ScreenCapture(method)
            self.logger.info(f"截图方法已切换到: {method.value}")
            return True
        except Exception as e:
            self.logger.error(f"切换截图方法失败: {e}")
            return False

    def ensure_foreground_and_warmup(self, sleep_ms: int = 200) -> bool:
        """将窗口置前并预热一次截图，降低首次波动"""
        try:
            window = self._get_current_window()
            if not window:
                return False
            try:
                self.window_manager.bring_to_front(window)
            except Exception:
                pass
            time.sleep(max(0, sleep_ms) / 1000.0)
            try:
                # 预热一次截图
                self.get_screenshot()
            except Exception:
                pass
            return True
        except Exception as e:
            self.logger.debug(f"预热失败: {e}")
            return False

    # ===== 调试工具 =====
    def set_debug(self, enabled: bool):
        """设置识别调试（保存识别截图）开关"""
        self.debug_enabled = bool(enabled)
        self.logger.info(f"识别调试已{'开启' if self.debug_enabled else '关闭'}")

    def _save_debug_recognition(self,
                                img: np.ndarray,
                                bbox: Tuple[int, int, int, int],
                                rel_x: int,
                                rel_y: int,
                                template: np.ndarray,
                                template_path: str,
                                confidence: float):
        """保存识别位置的调试截图
        - img: 当前窗口截图（相对窗口客户区）
        - bbox: 窗口客户区在屏幕上的绝对坐标 (left, top, right, bottom)
        - rel_x, rel_y: 识别到的点在 img 内的相对坐标
        - template: 模板图，用于估算裁剪大小
        - template_path: 模板路径，用于命名
        - confidence: 置信度
        保存内容：
          1) 带标注的全窗口图（圈出识别点、标注文本）
        """
        try:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            name = Path(template_path).stem or "template"
            conf_str = f"{confidence:.3f}".replace(".", "_")

            # 复制一份用于绘制标注
            annotated = img.copy()
            h, w = annotated.shape[:2]

            # 标注中心点与简单框
            center = (int(rel_x), int(rel_y))
            cv2.circle(annotated, center, 8, (0, 0, 255), 2)
            cv2.drawMarker(annotated, center, (0, 0, 255), markerType=cv2.MARKER_CROSS, markerSize=16, thickness=2)

            # 估算框大小：取模板较大边为参考，放大系数 1.2
            th, tw = (template.shape[0], template.shape[1]) if template is not None else (80, 80)
            box_size = int(max(th, tw) * 1.2)
            half = max(20, box_size // 2)
            x1 = max(0, center[0] - half)
            y1 = max(0, center[1] - half)
            x2 = min(w - 1, center[0] + half)
            y2 = min(h - 1, center[1] + half)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 255), 2)

            # 文本标注
            text = f"{name} conf={confidence:.3f}"
            cv2.putText(annotated, text, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2, cv2.LINE_AA)
            abs_pos = (bbox[0] + center[0], bbox[1] + center[1])
            cv2.putText(annotated, f"pos={abs_pos}", (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 200, 0), 2, cv2.LINE_AA)

            # 保存标注图
            ann_path = self.debug_dir / f"annotated_{name}_{timestamp}_{conf_str}.png"
            cv2.imwrite(str(ann_path), annotated)

            self.logger.info(f"调试截图已保存: {ann_path.name}")
        except Exception as e:
            self.logger.debug(f"保存调试截图异常: {e}")
    
    def clear_caches(self):
        """清理所有缓存"""
        self.image_matcher.clear_cache()
        self.window_manager._window_cache.clear()
        self._current_window = None
        
    def set_input_method(self, method: InputMethod, options: Dict[str, Any] = None):
        """动态切换输入方法"""
        if method != self.input_method or (options or {}) != self.input_options:
            # 先清理旧控制器状态，避免残留句柄/捕获/合成指针设备
            try:
                if hasattr(self, 'mouse_controller') and hasattr(self.mouse_controller, 'cleanup'):
                    self.mouse_controller.cleanup()
            except Exception:
                pass

            self.input_method = method
            self.input_options = options or {}
            # 清理窗口缓存，避免使用过期句柄
            try:
                self.window_manager._window_cache.clear()
            except Exception:
                pass
            self._current_window = None
            hwnd = None
            
            if method in [InputMethod.WIN32_MESSAGE, InputMethod.WIN32_SEIZE]:
                window = self._get_current_window()
                if window and sys.platform == "win32":
                    hwnd = getattr(window, "_hWnd", None)
                    if hwnd is None:
                        try:
                            import win32gui
                            hwnd = win32gui.FindWindow(None, window.title)
                        except:
                            pass
            
            self.mouse_controller = MouseController(method, hwnd, options=self.input_options)
            self.logger.info(f"输入方法已切换到: {method.value}, 选项: {self.input_options}")
            # 首次使用前尝试刷新最新 hwnd 到控制器
            try:
                window = self._get_current_window()
                self._refresh_hwnd_for_win32(window)
            except Exception:
                pass
            # 切换后短暂等待，降低首轮波动
            try:
                time.sleep(0.15)
            except Exception:
                pass


# 示例使用
if __name__ == "__main__":
    # 设置日志
    logging.basicConfig(level=logging.INFO, 
                       format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    # 创建自动化工具
    tool = GameAutomationTool("记事本", 
                            input_method=InputMethod.PYAUTOGUI,
                            screencap_method=ScreencapMethod.MSS)
    
    # 检查窗口是否可用
    if tool.is_window_available():
        print("窗口可用")
        
        # 保存截图
        tool.save_current_screenshot("screenshot.png")
        
        # 获取性能统计
        stats = tool.get_performance_stats()
        print(f"性能统计: {stats}")
    else:
        print("窗口不可用")