"""
任务工厂模块
提供统一的任务创建和配置管理机制
"""

import logging
from typing import Dict, Any, Optional, List, Type, Callable
from pathlib import Path
import importlib
import inspect

from core.automation_tool import GameAutomationTool
from core.task_system import (
    BaseTask, TaskResult, TaskStatus,
    TemplateClickTask, WaitForTemplateTask, SequenceTask, CustomTask
)
from core.behavior_tree_tasks import (
    BehaviorTreeTask, ConditionalSequenceTask, ParallelMonitorTask, PopupHandlerTask,
    create_advanced_login_task, create_monitoring_login_task, create_behavior_tree_login_task
)


class TaskFactory:
    """任务工厂类"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self._task_types: Dict[str, Type[BaseTask]] = {}
        self._task_builders: Dict[str, Callable] = {}
        
        # 注册内置任务类型
        self._register_builtin_tasks()
    
    def _register_builtin_tasks(self):
        """注册内置任务类型"""
        # 基础任务类型
        self.register_task_type("template_click", TemplateClickTask)
        self.register_task_type("wait_template", WaitForTemplateTask)
        self.register_task_type("sequence", SequenceTask)
        self.register_task_type("custom", CustomTask)
        
        # 高级任务类型
        self.register_task_type("behavior_tree", BehaviorTreeTask)
        self.register_task_type("conditional_sequence", ConditionalSequenceTask)
        self.register_task_type("parallel_monitor", ParallelMonitorTask)
        self.register_task_type("popup_handler", PopupHandlerTask)
    
    def register_task_type(self, task_type: str, task_class: Type[BaseTask]):
        """注册任务类型"""
        self._task_types[task_type] = task_class
        self.logger.debug(f"注册任务类型: {task_type}")
    
    def register_task_builder(self, task_type: str, builder_func: Callable):
        """注册任务构建器"""
        self._task_builders[task_type] = builder_func
        self.logger.debug(f"注册任务构建器: {task_type}")
    
    def create_task(self, task_config: Dict[str, Any], template_dir: Path) -> Optional[BaseTask]:
        """根据配置创建任务"""
        task_type = task_config.get("type", "template_click")
        task_name = task_config.get("name", "未命名任务")
        
        try:
            # 优先使用构建器
            if task_type in self._task_builders:
                return self._task_builders[task_type](task_config, template_dir)
            
            # 使用注册的任务类型
            elif task_type in self._task_types:
                return self._create_basic_task(task_config, template_dir)
            
            else:
                self.logger.error(f"未知的任务类型: {task_type}")
                return None
                
        except Exception as e:
            self.logger.error(f"创建任务失败 {task_name}: {e}")
            return None
    
    def _create_basic_task(self, task_config: Dict[str, Any], template_dir: Path) -> Optional[BaseTask]:
        """创建基础任务"""
        task_type = task_config["type"]
        task_class = self._task_types[task_type]
        task_name = task_config.get("name", "未命名任务")
        description = task_config.get("description", "")
        timeout = task_config.get("timeout", 300.0)
        enabled = task_config.get("enabled", True)
        parameters = task_config.get("parameters", {})
        
        # 处理模板路径
        if "template_path" in parameters:
            template_path = template_dir / parameters["template_path"]
            parameters["template_path"] = str(template_path)
        
        # 根据任务类型创建
        if task_type == "template_click":
            template_path = parameters.get("template_path")
            if not template_path:
                raise ValueError("template_click任务缺少template_path参数")
            
            task = TemplateClickTask(task_name, template_path, description, timeout=timeout)
            
        elif task_type == "wait_template":
            template_path = parameters.get("template_path")
            if not template_path:
                raise ValueError("wait_template任务缺少template_path参数")
            
            task = WaitForTemplateTask(task_name, template_path, description, timeout=timeout)
            
        elif task_type == "sequence":
            task = SequenceTask(task_name, description, timeout=timeout)
            # 添加子任务
            subtasks_config = parameters.get("subtasks", [])
            for subtask_config in subtasks_config:
                subtask = self.create_task(subtask_config, template_dir)
                if subtask:
                    task.add_subtask(subtask)
        
        elif task_type == "conditional_sequence":
            task = ConditionalSequenceTask(task_name, description, timeout=timeout)
            # 添加子任务
            subtasks_config = parameters.get("subtasks", [])
            for subtask_config in subtasks_config:
                subtask = self.create_task(subtask_config, template_dir)
                if subtask:
                    task.add_subtask(subtask)
            
            # 添加中断处理器
            interrupt_handlers_config = parameters.get("interrupt_handlers", [])
            for handler_config in interrupt_handlers_config:
                handler = self.create_task(handler_config, template_dir)
                if handler:
                    task.add_interrupt_handler(handler)
        
        elif task_type == "parallel_monitor":
            task = ParallelMonitorTask(task_name, description, timeout=timeout)
            # 添加监控项
            monitors_config = parameters.get("monitors", [])
            for monitor_config in monitors_config:
                monitor_name = monitor_config.get("name", "未命名监控")
                priority = monitor_config.get("priority", 0)
                continuous = monitor_config.get("continuous", True)
                
                # 创建条件函数
                condition_config = monitor_config.get("condition", {})
                condition_func = self._create_condition_function(condition_config, template_dir)
                
                # 创建处理任务
                handler_config = monitor_config.get("handler", {})
                handler_task = self.create_task(handler_config, template_dir)
                
                if condition_func and handler_task:
                    task.add_monitor(monitor_name, condition_func, handler_task, priority, continuous)
        
        elif task_type == "popup_handler":
            popup_templates = parameters.get("popup_templates", [])
            # 处理弹窗模板路径
            processed_templates = []
            for template in popup_templates:
                if not template.startswith("/") and not template.startswith("\\"):
                    processed_templates.append(str(template_dir / template))
                else:
                    processed_templates.append(template)
            
            task = PopupHandlerTask(task_name, processed_templates, description, timeout=timeout)
        
        elif task_type == "behavior_tree":
            behavior_tree_config = parameters.get("behavior_tree", {})
            if not behavior_tree_config:
                raise ValueError("behavior_tree任务缺少behavior_tree配置")
            
            task = BehaviorTreeTask(
                task_name, 
                behavior_tree_config, 
                description, 
                timeout=timeout,
                template_dir=str(template_dir)
            )
        
        elif task_type == "custom":
            # 自定义任务需要提供执行函数
            execute_func = parameters.get("execute_func")
            if not execute_func:
                raise ValueError("custom任务缺少execute_func参数")
            
            task = CustomTask(task_name, execute_func, description=description, timeout=timeout)
        
        else:
            # 通用创建逻辑
            task = task_class(task_name, description=description, timeout=timeout)
        
        # 设置基本属性
        task.enabled = enabled
        task.set_config(parameters)
        
        return task
    
    def _build_login_task(self, task_config: Dict[str, Any], template_dir: Path) -> Optional[BaseTask]:
        """构建登录任务"""
        task_name = task_config.get("name", "登录任务")
        description = task_config.get("description", "自动执行游戏登录流程")
        timeout = task_config.get("timeout", 300.0)
        enabled = task_config.get("enabled", True)
        parameters = task_config.get("parameters", {})
        
        # 获取模板配置
        templates = parameters.get("templates", {})
        
        # 创建序列任务
        sequence_task = SequenceTask(task_name, description, timeout=timeout)
        sequence_task.enabled = enabled
        
        # 添加子任务
        subtasks = [
            {
                "type": "wait_template",
                "name": "等待登录页面",
                "parameters": {
                    "template_path": templates.get("login_page", "login_page_indicator.png"),
                    "wait_timeout": parameters.get("login_page_timeout", 30.0)
                }
            },
            {
                "type": "template_click",
                "name": "点击登录按钮",
                "parameters": {
                    "template_path": templates.get("login_button", "login_button.png"),
                    "max_attempts": parameters.get("login_attempts", 3)
                }
            },
            {
                "type": "wait_template",
                "name": "等待主页面",
                "parameters": {
                    "template_path": templates.get("main_menu", "main_menu_indicator.png"),
                    "wait_timeout": parameters.get("main_menu_timeout", 30.0)
                }
            }
        ]
        
        for subtask_config in subtasks:
            subtask = self.create_task(subtask_config, template_dir)
            if subtask:
                sequence_task.add_subtask(subtask)
        
        sequence_task.set_config(parameters)
        return sequence_task
    
    def _build_checkin_task(self, task_config: Dict[str, Any], template_dir: Path) -> Optional[BaseTask]:
        """构建签到任务"""
        task_name = task_config.get("name", "签到任务")
        description = task_config.get("description", "自动执行每日签到")
        timeout = task_config.get("timeout", 300.0)
        enabled = task_config.get("enabled", True)
        parameters = task_config.get("parameters", {})
        
        # 获取模板配置
        templates = parameters.get("templates", {})
        
        # 创建序列任务
        sequence_task = SequenceTask(task_name, description, timeout=timeout)
        sequence_task.enabled = enabled
        
        # 添加子任务
        subtasks = [
            {
                "type": "wait_template",
                "name": "确认主页面",
                "parameters": {
                    "template_path": templates.get("main_menu", "main_menu_indicator.png"),
                    "wait_timeout": parameters.get("main_menu_timeout", 10.0)
                }
            },
            {
                "type": "template_click",
                "name": "点击签到入口",
                "parameters": {
                    "template_path": templates.get("checkin_entry", "checkin_entry.png"),
                    "max_attempts": parameters.get("checkin_entry_attempts", 3)
                }
            },
            {
                "type": "wait_template",
                "name": "等待签到页面",
                "parameters": {
                    "template_path": templates.get("checkin_page", "checkin_page_indicator.png"),
                    "wait_timeout": parameters.get("checkin_page_timeout", 15.0)
                }
            },
            {
                "type": "template_click",
                "name": "点击签到确认",
                "parameters": {
                    "template_path": templates.get("checkin_confirm", "checkin_confirm_button.png"),
                    "max_attempts": parameters.get("checkin_confirm_attempts", 3)
                }
            },
            {
                "type": "wait_template",
                "name": "等待签到完成",
                "parameters": {
                    "template_path": templates.get("checkin_success", "checkin_success_indicator.png"),
                    "wait_timeout": parameters.get("checkin_success_timeout", 10.0)
                }
            }
        ]
        
        for subtask_config in subtasks:
            subtask = self.create_task(subtask_config, template_dir)
            if subtask:
                sequence_task.add_subtask(subtask)
        
        sequence_task.set_config(parameters)
        return sequence_task
    
    def _create_condition_function(self, condition_config: Dict[str, Any], template_dir: Path) -> Optional[Callable]:
        """根据配置创建条件函数"""
        condition_type = condition_config.get("type")
        
        if condition_type == "template_exists":
            template_path = condition_config.get("template_path")
            threshold = condition_config.get("threshold", 0.85)
            
            if not template_path:
                return None
            
            # 处理相对路径
            if not template_path.startswith("/") and not template_path.startswith("\\"):
                template_path = str(template_dir / template_path)
            
            def condition_func(tool: GameAutomationTool) -> bool:
                return tool.find_template(template_path, threshold=threshold) is not None
            
            return condition_func
        
        elif condition_type == "always_true":
            return lambda tool: True
        
        elif condition_type == "always_false":
            return lambda tool: False
        
        elif condition_type == "multiple_templates":
            # 检查多个模板中任意一个存在
            templates = condition_config.get("templates", [])
            threshold = condition_config.get("threshold", 0.85)
            
            processed_templates = []
            for template in templates:
                if not template.startswith("/") and not template.startswith("\\"):
                    processed_templates.append(str(template_dir / template))
                else:
                    processed_templates.append(template)
            
            def condition_func(tool: GameAutomationTool) -> bool:
                for template_path in processed_templates:
                    if tool.find_template(template_path, threshold=threshold):
                        return True
                return False
            
            return condition_func
        
        else:
            self.logger.warning(f"未知的条件类型: {condition_type}")
            return None
    
    def get_available_task_types(self) -> List[str]:
        """获取可用的任务类型"""
        return list(self._task_types.keys()) + list(self._task_builders.keys())
    
    def load_task_plugins(self, plugins_dir: str = "plugins/tasks"):
        """加载任务插件"""
        plugins_path = Path(plugins_dir)
        if not plugins_path.exists():
            return
        
        try:
            for plugin_file in plugins_path.glob("*.py"):
                if plugin_file.name.startswith("_"):
                    continue
                
                module_name = f"plugins.tasks.{plugin_file.stem}"
                module = importlib.import_module(module_name)
                
                # 查找任务类
                for name, obj in inspect.getmembers(module):
                    if (inspect.isclass(obj) and 
                        issubclass(obj, BaseTask) and 
                        obj != BaseTask):
                        task_type = getattr(obj, 'TASK_TYPE', name.lower())
                        self.register_task_type(task_type, obj)
                
                # 查找构建器函数
                for name, obj in inspect.getmembers(module):
                    if (inspect.isfunction(obj) and 
                        hasattr(obj, 'TASK_BUILDER')):
                        builder_type = getattr(obj, 'TASK_BUILDER')
                        self.register_task_builder(builder_type, obj)
                
                self.logger.info(f"加载任务插件: {plugin_file.name}")
                
        except Exception as e:
            self.logger.error(f"加载任务插件失败: {e}")


# 全局任务工厂实例
_task_factory: Optional[TaskFactory] = None

def get_task_factory() -> TaskFactory:
    """获取任务工厂实例"""
    global _task_factory
    if _task_factory is None:
        _task_factory = TaskFactory()
    return _task_factory