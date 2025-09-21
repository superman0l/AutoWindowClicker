"""
主应用程序控制器
整合各个模块，提供统一的应用程序接口
"""

import time
import logging
import threading
from typing import Dict, Any, Optional, Callable, List
from datetime import datetime, timedelta
from pathlib import Path

from core.automation_tool import GameAutomationTool, InputMethod, ScreencapMethod
from core.task_system import TaskManager, BaseTask, TaskStatus, TaskResult
from core.config_manager import ConfigManager, AutomationConfig, TaskConfig
from core.task_factory import get_task_factory


class ApplicationController:
    """应用程序主控制器"""
    
    def __init__(self, config_dir: str = "config"):
        # 初始化组件
        self.config_manager = ConfigManager(config_dir)
        self.task_manager = TaskManager()
        self.task_factory = get_task_factory()
        self.automation_tool: Optional[GameAutomationTool] = None
        
        # 设置日志
        self._setup_logging()
        self.logger = logging.getLogger(__name__)
        
        # 应用状态
        self.is_running = False
        self.is_paused = False
        self.current_cycle = 0
        self.last_execution_time = 0.0
        self.next_execution_time = 0.0
        
        # 线程控制
        self._execution_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # 状态回调
        self.status_callbacks: List[Callable[[Dict[str, Any]], None]] = []

        # 调试开关（用于识别时保存标注截图）
        self.debug_enabled: bool = False
        
        # 初始化
        self._initialize()
    
    def _setup_logging(self):
        """设置日志系统"""
        log_dir = Path("logs")
        log_dir.mkdir(exist_ok=True)
        
        # 创建日志格式
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        
        # 文件处理器
        file_handler = logging.FileHandler(
            log_dir / "automation.log", 
            encoding='utf-8'
        )
        file_handler.setFormatter(formatter)
        
        # 控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        
        # 配置根日志器
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        root_logger.addHandler(file_handler)
        root_logger.addHandler(console_handler)
    
    def _initialize(self):
        """初始化应用程序"""
        # 加载配置
        config = self.config_manager.load_config()
        
        # 设置日志级别
        logging.getLogger().setLevel(getattr(logging, config.log_level.upper()))
        
        # 读取输入与截图配置（来自全局设置，可缺省）
        try:
            global_settings = self.config_manager._load_global_settings()
        except Exception:
            global_settings = {}
        input_method_str = (global_settings or {}).get("input_method", "pydirectinput").lower()
        input_options = (global_settings or {}).get("input_options", {}) or {}
        screencap_method_str = (global_settings or {}).get("screencap_method", "mss").lower()

        # 字符串映射到枚举
        method_map = {
            "pydirectinput": InputMethod.PYDIRECTINPUT,
            "pyautogui": InputMethod.PYAUTOGUI,
            "win32_message": InputMethod.WIN32_MESSAGE,
            "win32_seize": InputMethod.WIN32_SEIZE,
            "touch_injection": InputMethod.TOUCH_INJECTION,
        }
        screencap_map = {
            "mss": ScreencapMethod.MSS,
            "pyautogui": ScreencapMethod.PYAUTOGUI,
            "win32_gdi": ScreencapMethod.WIN32_GDI,
        }
        input_method = method_map.get(input_method_str, InputMethod.PYDIRECTINPUT)
        screencap_method = screencap_map.get(screencap_method_str, ScreencapMethod.MSS)

        # 初始化自动化工具（带入配置）
        self.automation_tool = GameAutomationTool(
            config.window.title,
            input_method=input_method,
            screencap_method=screencap_method,
            input_options=input_options,
        )
        # 同步调试开关到自动化工具
        try:
            self.automation_tool.set_debug(self.debug_enabled)
        except Exception:
            pass
        
        # 加载任务插件
        self.task_factory.load_task_plugins()
        
        # 初始化任务
        self._initialize_tasks(config)
        
        self.logger.info("应用程序初始化完成")
    
    def _initialize_tasks(self, config: AutomationConfig):
        """初始化任务"""
        template_dir = Path(config.template_dir)
        
        # 清空现有任务
        self.task_manager.tasks.clear()
        self.task_manager.task_order.clear()
        
        for task_config in config.tasks:
            task = self._create_task_from_config(task_config, template_dir)
            if task:
                self.task_manager.register_task(task)
    
    def _create_task_from_config(self, task_config: TaskConfig, template_dir: Path) -> Optional[BaseTask]:
        """从配置创建任务"""
        try:
            # 构建任务配置字典 - 保持正确的结构
            task_dict = {
                "name": task_config.name,
                "enabled": task_config.enabled,
                "timeout": task_config.timeout,
                "type": task_config.parameters.get("type", "template_click"),
                "description": task_config.parameters.get("description", ""),
                "parameters": task_config.parameters  # 保持完整的参数结构
            }
            
            # 使用任务工厂创建任务
            task = self.task_factory.create_task(task_dict, template_dir)
            
            if task:
                self.logger.info(f"成功创建任务: {task_config.name} (类型: {task_config.parameters.get('type', 'unknown')})")
                self.logger.debug(f"任务参数: {task_config.parameters}")
            else:
                self.logger.error(f"创建任务失败: {task_config.name}")
            
            return task
            
        except Exception as e:
            self.logger.error(f"创建任务异常 {task_config.name}: {e}")
            return None
    
    def add_status_callback(self, callback: Callable[[Dict[str, Any]], None]):
        """添加状态回调函数"""
        self.status_callbacks.append(callback)
    
    def remove_status_callback(self, callback: Callable[[Dict[str, Any]], None]):
        """移除状态回调函数"""
        if callback in self.status_callbacks:
            self.status_callbacks.remove(callback)
    
    def _notify_status_change(self):
        """通知状态变化"""
        status = self.get_status()
        for callback in self.status_callbacks:
            try:
                callback(status)
            except Exception as e:
                self.logger.error(f"状态回调执行失败: {e}")
    
    def get_status(self) -> Dict[str, Any]:
        """获取应用程序状态"""
        task_summary = self.task_manager.get_task_status_summary()
        config = self.config_manager.get_config()
        
        return {
            "is_running": self.is_running,
            "is_paused": self.is_paused,
            "current_cycle": self.current_cycle,
            "last_execution_time": self.last_execution_time,
            "next_execution_time": self.next_execution_time,
            "window_title": config.window.title,
            "execution_interval": config.execution_interval,
            "tasks": task_summary,
            "window_available": self.automation_tool.is_window_available() if self.automation_tool else False,
            "available_task_types": self.task_factory.get_available_task_types(),
            "debug_enabled": self.debug_enabled
        }
    
    def start(self):
        """启动自动化"""
        if self.is_running:
            self.logger.warning("应用程序已在运行")
            return
        
        if not self.automation_tool:
            self.logger.error("自动化工具未初始化")
            return
        
        self.is_running = True
        self.is_paused = False
        self._stop_event.clear()
        
        # 启动执行线程
        self._execution_thread = threading.Thread(
            target=self._execution_loop,
            name="AutomationExecutionThread"
        )
        self._execution_thread.daemon = True
        self._execution_thread.start()
        
        self.logger.info("自动化程序已启动")
        self._notify_status_change()
    
    def stop(self):
        """停止自动化"""
        if not self.is_running:
            return
        
        self.is_running = False
        self._stop_event.set()
        
        # 停止任务管理器
        self.task_manager.stop_execution()
        
        # 等待执行线程结束
        if self._execution_thread and self._execution_thread.is_alive():
            self._execution_thread.join(timeout=5.0)
        
        self.logger.info("自动化程序已停止")
        self._notify_status_change()
    
    def pause(self):
        """暂停自动化"""
        if self.is_running:
            self.is_paused = True
            self.logger.info("自动化程序已暂停")
            self._notify_status_change()
    
    def resume(self):
        """恢复自动化"""
        if self.is_running and self.is_paused:
            self.is_paused = False
            self.logger.info("自动化程序已恢复")
            self._notify_status_change()
    
    def _execution_loop(self):
        """执行循环"""
        config = self.config_manager.get_config()
        
        while self.is_running and not self._stop_event.is_set():
            try:
                current_time = time.time()
                
                # 检查是否需要执行
                if (self.last_execution_time == 0 or 
                    current_time - self.last_execution_time >= config.execution_interval):
                    
                    if not self.is_paused:
                        self._execute_cycle()
                    
                    self.last_execution_time = current_time
                    self.next_execution_time = current_time + config.execution_interval
                    self.current_cycle += 1
                    
                    self._notify_status_change()
                
                # 短暂休眠，避免CPU占用过高
                time.sleep(1.0)
                
            except Exception as e:
                self.logger.error(f"执行循环异常: {e}")
                time.sleep(5.0)  # 出错时等待更长时间
    
    def _execute_cycle(self):
        """执行一个周期"""
        self.logger.info(f"开始执行周期 #{self.current_cycle + 1}")
        
        if not self.automation_tool.is_window_available():
            self.logger.warning("目标窗口不可用，跳过本次执行")
            return
        
        # 执行所有启用的任务
        results = self.task_manager.execute_all_tasks(self.automation_tool)
        
        # 统计结果
        success_count = sum(1 for r in results.values() if r.status == TaskStatus.SUCCESS)
        total_count = len(results)
        
        self.logger.info(f"周期 #{self.current_cycle + 1} 完成: {success_count}/{total_count} 任务成功")
    
    def execute_task(self, task_name: str) -> Optional[TaskResult]:
        """手动执行单个任务"""
        if not self.automation_tool:
            return TaskResult(TaskStatus.FAILED, "自动化工具未初始化")
        
        if not self.automation_tool.is_window_available():
            return TaskResult(TaskStatus.FAILED, "目标窗口不可用")
        
        return self.task_manager.execute_task(task_name, self.automation_tool)
    
    def reload_config(self):
        """重新加载配置"""
        try:
            # 重新初始化
            self._initialize()
            self.logger.info("配置重新加载完成")
            self._notify_status_change()
            return True
        except Exception as e:
            self.logger.error(f"重新加载配置失败: {e}")
            return False
    
    def get_task_list(self) -> List[Dict[str, Any]]:
        """获取任务列表"""
        tasks = []
        for task_name, task in self.task_manager.tasks.items():
            # 获取任务配置
            task_config = self.config_manager.get_task_config(task_name)
            task_type = task_config.parameters.get('type', 'unknown') if task_config else 'unknown'
            
            tasks.append({
                "name": task.name,
                "type": task_type,
                "description": task.description,
                "enabled": task.enabled,
                "status": task.status.value,
                "timeout": task.timeout,
                "last_result": {
                    "status": task.result.status.value if task.result else "未执行",
                    "message": task.result.message if task.result else "",
                    "execution_time": task.result.execution_time if task.result else 0.0
                } if task.result else None
            })
        return tasks
    
    def enable_task(self, task_name: str, enabled: bool = True) -> bool:
        """启用/禁用任务"""
        try:
            self.task_manager.enable_task(task_name, enabled)
            # 更新配置
            self.config_manager.update_task_config(task_name, enabled=enabled)
            self._notify_status_change()
            return True
        except Exception as e:
            self.logger.error(f"设置任务状态失败: {e}")
            return False
    
    def add_custom_task(self, task_name: str, task_type: str, parameters: Dict[str, Any]) -> bool:
        """添加自定义任务"""
        try:
            # 创建任务配置
            task_config = TaskConfig(
                name=task_name,
                enabled=True,
                timeout=parameters.get('timeout', 300.0),
                parameters={
                    'type': task_type,
                    **parameters
                }
            )
            
            # 保存到配置
            if self.config_manager.add_task_config(task_config):
                # 重新初始化任务
                self._initialize_tasks(self.config_manager.get_config())
                self._notify_status_change()
                return True
            
        except Exception as e:
            self.logger.error(f"添加自定义任务失败: {e}")
        
        return False
    
    def remove_task(self, task_name: str) -> bool:
        """移除任务"""
        try:
            # 从任务管理器移除
            self.task_manager.remove_task(task_name)
            # 从配置移除
            self.config_manager.remove_task_config(task_name)
            self._notify_status_change()
            return True
        except Exception as e:
            self.logger.error(f"移除任务失败: {e}")
            return False
    
    def update_window_title(self, title: str) -> bool:
        """更新窗口标题"""
        try:
            # 更新配置
            self.config_manager.update_window_config(title=title)
            
            # 重新初始化自动化工具（沿用当前输入/截图设置）
            prev_method = self.automation_tool.input_method if self.automation_tool else InputMethod.PYDIRECTINPUT
            prev_screencap = self.automation_tool.screencap_method if self.automation_tool else ScreencapMethod.MSS
            prev_options = self.automation_tool.input_options if self.automation_tool else {}
            self.automation_tool = GameAutomationTool(
                title,
                input_method=prev_method,
                screencap_method=prev_screencap,
                input_options=prev_options,
            )
            # 同步调试开关
            try:
                self.automation_tool.set_debug(self.debug_enabled)
            except Exception:
                pass
            
            self.logger.info(f"窗口标题已更新: {title}")
            self._notify_status_change()
            return True
        except Exception as e:
            self.logger.error(f"更新窗口标题失败: {e}")
            return False
    
    def take_screenshot(self, save_path: str = None) -> bool:
        """截取当前窗口截图"""
        if not self.automation_tool:
            return False
        
        if save_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            save_path = f"screenshots/screenshot_{timestamp}.png"
        
        # 确保目录存在
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        
        return self.automation_tool.save_current_screenshot(save_path)

    def set_debug_enabled(self, enabled: bool) -> bool:
        """设置识别调试（保存识别位置截图）开关"""
        self.debug_enabled = bool(enabled)
        if self.automation_tool:
            try:
                self.automation_tool.set_debug(self.debug_enabled)
            except Exception:
                pass
        self.logger.info(f"识别调试已{'开启' if self.debug_enabled else '关闭'}")
        self._notify_status_change()
        return True
    
    def get_execution_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """获取执行历史"""
        history = self.task_manager.execution_history[-limit:]
        
        formatted_history = []
        for entry in history:
            formatted_history.append({
                "task_name": entry["task_name"],
                "status": entry["result"].status.value,
                "message": entry["result"].message,
                "execution_time": entry["result"].execution_time,
                "timestamp": datetime.fromtimestamp(entry["timestamp"]).strftime("%Y-%m-%d %H:%M:%S")
            })
        
        return formatted_history
    
    def cleanup(self):
        """清理资源"""
        self.stop()
        
        # 清理模板缓存
        if self.automation_tool:
            self.automation_tool.image_matcher.clear_cache()
        
        self.logger.info("应用程序已清理")


# 全局应用程序实例
_app_instance: Optional[ApplicationController] = None

def get_app_instance(config_dir: str = "config") -> ApplicationController:
    """获取应用程序实例（单例模式）"""
    global _app_instance
    if _app_instance is None:
        _app_instance = ApplicationController(config_dir)
    return _app_instance

def cleanup_app():
    """清理应用程序实例"""
    global _app_instance
    if _app_instance:
        _app_instance.cleanup()
        _app_instance = None