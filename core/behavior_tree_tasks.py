"""
行为树任务集成模块
将行为树与现有任务系统进行集成，保持配置管理和GUI兼容性
"""

import time
import logging
from typing import Dict, List, Optional, Any, Callable
from abc import ABC, abstractmethod

from core.automation_tool import GameAutomationTool
from core.task_system import BaseTask, TaskResult, TaskStatus, SequenceTask
from core.behavior_tree import (
    BehaviorTree, BehaviorContext, BehaviorNodeStatus,
    SequenceNode, SelectorNode, ParallelNode, RetryNode, TimeoutNode,
    LoopNode, WhileNode, ConditionNode, ActionNode, WaitForTemplateNode, ClickTemplateNode, ClickThenWaitNode
)


class BehaviorTreeTask(BaseTask):
    """行为树任务 - 将行为树包装为标准任务"""
    
    def __init__(self, name: str, behavior_tree_config: Dict[str, Any] = None, description: str = "", **kwargs):
        # 提取 template_dir 参数，避免传递给 BaseTask
        template_dir = kwargs.pop("template_dir", "templates")
        
        super().__init__(name, description, **kwargs)
        self.behavior_tree_config = behavior_tree_config or {}
        self.behavior_tree = None
        self._is_running = False
        self._template_dir = template_dir
    
    def _build_behavior_tree(self) -> BehaviorTree:
        """根据配置构建行为树"""
        if self.behavior_tree:
            return self.behavior_tree
        
        tree_config = self.behavior_tree_config
        tree_name = tree_config.get("name", self.name)
        root_config = tree_config.get("root", {})
        
        if not root_config:
            raise ValueError("行为树配置缺少根节点定义")
        
        # 构建根节点
        root_node = self._build_node(root_config)
        
        # 创建行为树
        self.behavior_tree = BehaviorTree(tree_name, root_node)
        return self.behavior_tree
    
    def _build_node(self, node_config: Dict[str, Any]) -> Any:
        """根据配置构建行为树节点"""
        # 检查节点是否被禁用
        if node_config.get("_disabled", False):
            self.logger.info(f"跳过被禁用的节点: {node_config.get('name', '未命名节点')}")
            # 返回一个总是成功的空动作节点
            return ActionNode(
                f"已禁用-{node_config.get('name', '未命名节点')}", 
                lambda context: BehaviorNodeStatus.SUCCESS
            )
        
        node_type = node_config.get("type")
        node_name = node_config.get("name", "未命名节点")
        
        if node_type == "sequence":
            node = SequenceNode(node_name)
            children_configs = node_config.get("children", [])
            for child_config in children_configs:
                child_node = self._build_node(child_config)
                node.add_child(child_node)
            return node
            
        elif node_type == "selector":
            node = SelectorNode(node_name)
            children_configs = node_config.get("children", [])
            for child_config in children_configs:
                child_node = self._build_node(child_config)
                node.add_child(child_node)
            return node
            
        elif node_type == "parallel":
            success_policy = node_config.get("success_policy", "all")
            failure_policy = node_config.get("failure_policy", "any")
            node = ParallelNode(node_name, success_policy, failure_policy)
            
            # 设置阈值策略
            if success_policy == "threshold":
                node.success_threshold = node_config.get("success_threshold", 1)
            if failure_policy == "threshold":
                node.failure_threshold = node_config.get("failure_threshold", 1)
            
            children_configs = node_config.get("children", [])
            for child_config in children_configs:
                child_node = self._build_node(child_config)
                node.add_child(child_node)
            return node
            
        elif node_type == "retry":
            max_retries = node_config.get("max_retries", 3)
            retry_delay = node_config.get("retry_delay", 0.0)
            backoff_factor = node_config.get("backoff_factor", 1.0)
            child_config = node_config.get("child", {})
            child_node = self._build_node(child_config)
            return RetryNode(node_name, child_node, max_retries, retry_delay=retry_delay, backoff_factor=backoff_factor)
            
        elif node_type == "timeout":
            timeout = node_config.get("timeout", 30.0)
            child_config = node_config.get("child", {})
            child_node = self._build_node(child_config)
            return TimeoutNode(node_name, child_node, timeout)
            
        elif node_type == "loop":
            max_iterations = node_config.get("max_iterations", -1)
            break_on_failure = node_config.get("break_on_failure", True)
            child_config = node_config.get("child", {})
            child_node = self._build_node(child_config)
            return LoopNode(node_name, child_node, max_iterations, break_on_failure)
            
        elif node_type == "while":
            condition_name = node_config.get("condition")
            condition_params = node_config.get("condition_params", {})
            condition_func = self._get_condition_function(condition_name, condition_params)
            child_config = node_config.get("child", {})
            child_node = self._build_node(child_config)
            return WhileNode(node_name, child_node, condition_func)
            
        elif node_type == "wait_template":
            template_path = node_config.get("template_path")
            if not template_path:
                raise ValueError(f"wait_template节点缺少template_path参数: {node_name}")
            
            # 处理相对路径
            if not template_path.startswith("/") and not template_path.startswith("\\"):
                template_path = f"{self._template_dir}/{template_path}"
            
            threshold = node_config.get("threshold", 0.85)
            timeout_val = node_config.get("timeout", None)
            wait_node = WaitForTemplateNode(f"{node_name}-wait", template_path, threshold)
            if isinstance(timeout_val, (int, float)) and timeout_val and timeout_val > 0:
                # 用超时装饰器包装等待节点，使配置中的 timeout 生效
                return TimeoutNode(node_name, wait_node, float(timeout_val))
            else:
                return wait_node
            
        elif node_type == "click_template":
            template_path = node_config.get("template_path")
            if not template_path:
                raise ValueError(f"click_template节点缺少template_path参数: {node_name}")
            
            # 处理相对路径
            if not template_path.startswith("/") and not template_path.startswith("\\"):
                template_path = f"{self._template_dir}/{template_path}"
            
            threshold = node_config.get("threshold", 0.85)
            hold_time = node_config.get("hold_time", None)
            post_delay = node_config.get("post_delay", None)
            return ClickTemplateNode(node_name, template_path, threshold, hold_time=hold_time, post_delay=post_delay)
        
        elif node_type == "click_then_wait":
            # 必填参数
            click_template = node_config.get("click_template")
            wait_templates = node_config.get("wait_templates")
            if not click_template:
                raise ValueError(f"click_then_wait 节点缺少 click_template 参数: {node_name}")
            if not wait_templates:
                raise ValueError(f"click_then_wait 节点缺少 wait_templates 参数: {node_name}")
            
            # 统一处理模板路径（支持字符串或数组）
            def _norm_path(p: str) -> str:
                if p.startswith("/") or p.startswith("\\"):
                    return p
                return f"{self._template_dir}/{p}"
            
            click_template = _norm_path(click_template)
            if isinstance(wait_templates, str):
                wait_templates = [wait_templates]
            wait_templates = [_norm_path(p) for p in wait_templates]
            
            # 可选参数
            click_threshold = node_config.get("click_threshold", 0.85)
            wait_threshold = node_config.get("wait_threshold", 0.85)
            pre_wait_click_timeout = node_config.get("pre_wait_click_timeout", 0.0)
            after_click_delay = node_config.get("after_click_delay", 0.0)
            wait_timeout = node_config.get("wait_timeout", 5.0)
            max_retries = node_config.get("max_retries", 3)
            retry_delay = node_config.get("retry_delay", 0.0)
            backoff_factor = node_config.get("backoff_factor", 1.0)
            check_before_click = node_config.get("check_before_click", True)
            click_hold_time = node_config.get("click_hold_time", None)
            click_post_delay = node_config.get("click_post_delay", None)
            
            return ClickThenWaitNode(
                node_name,
                click_template=click_template,
                wait_templates=wait_templates,
                click_threshold=click_threshold,
                wait_threshold=wait_threshold,
                pre_wait_click_timeout=pre_wait_click_timeout,
                after_click_delay=after_click_delay,
                wait_timeout=wait_timeout,
                max_retries=max_retries,
                retry_delay=retry_delay,
                backoff_factor=backoff_factor,
                check_before_click=check_before_click,
                click_hold_time=click_hold_time,
                click_post_delay=click_post_delay,
            )
            
        elif node_type == "condition":
            # 条件节点需要预定义的条件函数
            condition_name = node_config.get("condition")
            condition_params = node_config.get("params", {})
            condition_func = self._get_condition_function(condition_name, condition_params)
            return ConditionNode(node_name, condition_func)
            
        elif node_type == "action":
            # 动作节点需要预定义的动作函数
            action_name = node_config.get("action")
            action_params = node_config.get("params", {})
            action_func = self._get_action_function(action_name, action_params)
            return ActionNode(node_name, action_func)
            
        else:
            raise ValueError(f"未知的节点类型: {node_type}")
    
    def _get_condition_function(self, condition_name: str, params: Dict[str, Any]) -> Callable:
        """获取条件函数"""
        if condition_name == "template_exists":
            template_path = params.get("template_path")
            threshold = params.get("threshold", 0.85)
            
            # 处理相对路径
            if not template_path.startswith("/") and not template_path.startswith("\\"):
                template_path = f"{self._template_dir}/{template_path}"
            
            def condition_func(context: BehaviorContext) -> bool:
                return context.automation_tool.find_template(template_path, threshold=threshold) is not None
            
            return condition_func
            
        elif condition_name == "always_true":
            return lambda context: True
            
        elif condition_name == "always_false":
            return lambda context: False
            
        elif condition_name == "multiple_templates":
            # 检查多个模板中任意一个存在
            templates = params.get("templates", [])
            threshold = params.get("threshold", 0.85)
            
            processed_templates = []
            for template in templates:
                if not template.startswith("/") and not template.startswith("\\"):
                    processed_templates.append(f"{self._template_dir}/{template}")
                else:
                    processed_templates.append(template)
            
            def condition_func(context: BehaviorContext) -> bool:
                for template_path in processed_templates:
                    if context.automation_tool.find_template(template_path, threshold=threshold):
                        return True
                return False
            
            return condition_func
            
        else:
            raise ValueError(f"未知的条件函数: {condition_name}")
    
    def _get_action_function(self, action_name: str, params: Dict[str, Any]) -> Callable:
        """获取动作函数"""
        if action_name == "close_popup":
            popup_templates = params.get("popup_templates", [])
            close_buttons = params.get("close_buttons", [
                "templates/popup/close_button.png",
                "templates/popup/cancel_button.png",
                "templates/popup/ok_button.png"
            ])
            threshold = params.get("threshold", 0.8)
            
            # 处理相对路径
            popup_templates = [
                f"{self._template_dir}/{path}" if not path.startswith("/") and not path.startswith("\\") else path
                for path in popup_templates
            ]
            close_buttons = [
                f"{self._template_dir}/{path}" if not path.startswith("/") and not path.startswith("\\") else path
                for path in close_buttons
            ]
            
            def action_func(context: BehaviorContext) -> BehaviorNodeStatus:
                automation_tool = context.automation_tool
                
                # 检测弹窗
                for popup_template in popup_templates:
                    if automation_tool.find_template(popup_template, threshold=threshold):
                        # 尝试关闭弹窗
                        for close_btn in close_buttons:
                            if automation_tool.find_and_click(close_btn, threshold=threshold):
                                context.set_data("closed_popup", popup_template)
                                return BehaviorNodeStatus.SUCCESS
                
                return BehaviorNodeStatus.FAILURE
            
            return action_func
            
        elif action_name == "log_message":
            message = params.get("message", "动作执行")
            
            def action_func(context: BehaviorContext) -> BehaviorNodeStatus:
                self.logger.info(f"行为树动作: {message}")
                return BehaviorNodeStatus.SUCCESS
            
            return action_func
            
        else:
            raise ValueError(f"未知的动作函数: {action_name}")
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行行为树任务"""
        if self._is_running:
            return TaskResult(TaskStatus.FAILED, "行为树任务已在运行中")
        
        self._is_running = True
        try:
            # 构建行为树（如果还没构建）
            behavior_tree = self._build_behavior_tree()
            
            # 获取任务配置参数
            tree_timeout = self.get_config("tree_timeout", self.timeout)
            tick_interval = self.get_config("tick_interval", 0.1)
            
            self.logger.info(f"开始执行行为树任务: {self.name}")
            
            # 运行行为树
            result = behavior_tree.run(
                automation_tool=automation_tool,
                timeout=tree_timeout,
                tick_interval=tick_interval
            )
            
            # 将行为树结果转换为任务结果
            if result.status == TaskStatus.SUCCESS:
                return TaskResult(TaskStatus.SUCCESS, "行为树执行成功", result.data)
            elif result.status == TaskStatus.TIMEOUT:
                return TaskResult(TaskStatus.TIMEOUT, "行为树执行超时", result.data)
            else:
                return TaskResult(TaskStatus.FAILED, f"行为树执行失败: {result.message}", result.data)
                
        except Exception as e:
            self.logger.error(f"行为树任务执行异常: {e}")
            return TaskResult(TaskStatus.FAILED, f"行为树任务执行异常: {str(e)}")
        finally:
            self._is_running = False
    
    def pre_execute(self, automation_tool: GameAutomationTool) -> bool:
        """行为树任务预执行"""
        if self._is_running:
            return False
        return super().pre_execute(automation_tool)
    
    def post_execute(self, automation_tool: GameAutomationTool, result: TaskResult):
        """行为树任务后处理"""
        super().post_execute(automation_tool, result)
        
        # 停止行为树（如果还在运行）
        if self.behavior_tree and self.behavior_tree.is_running:
            self.behavior_tree.stop()


class ConditionalSequenceTask(SequenceTask):
    """条件序列任务 - 支持条件检查和中断处理的增强序列任务"""
    
    def __init__(self, name: str, description: str = "", **kwargs):
        super().__init__(name, description, **kwargs)
        self.interrupt_handlers: List[BaseTask] = []  # 中断处理任务列表
        self.conditions: List[Callable[[GameAutomationTool], bool]] = []  # 前置条件列表
    
    def add_interrupt_handler(self, handler: BaseTask):
        """添加中断处理任务"""
        self.interrupt_handlers.append(handler)
    
    def add_condition(self, condition: Callable[[GameAutomationTool], bool]):
        """添加执行条件"""
        self.conditions.append(condition)
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行条件序列任务"""
        stop_on_failure = self.get_config("stop_on_failure", True)
        check_interrupts = self.get_config("check_interrupts", True)
        interrupt_check_interval = self.get_config("interrupt_check_interval", 1.0)
        
        results = []
        
        # 检查前置条件
        for condition in self.conditions:
            if not condition(automation_tool):
                return TaskResult(TaskStatus.FAILED, "前置条件不满足")
        
        for i, task in enumerate(self.subtasks):
            self.logger.info(f"执行子任务 {i+1}/{len(self.subtasks)}: {task.name}")
            
            # 在执行子任务前检查中断
            if check_interrupts:
                interrupt_result = self._handle_interrupts(automation_tool)
                if interrupt_result:
                    results.append(interrupt_result)
            
            # 执行子任务
            result = task.run(automation_tool)
            results.append(result)
            
            # 检查子任务结果
            if result.status in [TaskStatus.FAILED, TaskStatus.TIMEOUT] and stop_on_failure:
                status = TaskStatus.TIMEOUT if result.status == TaskStatus.TIMEOUT else TaskStatus.FAILED
                status_text = "超时" if result.status == TaskStatus.TIMEOUT else "失败"
                return TaskResult(
                    status,
                    f"条件序列任务在子任务 '{task.name}' 处{status_text}",
                    {"completed_tasks": i, "results": results}
                )
        
        # 计算整体结果
        failed_count = sum(1 for r in results if r.status in [TaskStatus.FAILED, TaskStatus.TIMEOUT])
        timeout_count = sum(1 for r in results if r.status == TaskStatus.TIMEOUT)
        
        if failed_count == 0:
            return TaskResult(TaskStatus.SUCCESS, "条件序列任务全部完成", {"results": results})
        else:
            if timeout_count > 0:
                status = TaskStatus.TIMEOUT if stop_on_failure else TaskStatus.SUCCESS
                message = f"条件序列任务完成，{timeout_count} 个子任务超时，{failed_count - timeout_count} 个子任务失败"
            else:
                status = TaskStatus.FAILED if stop_on_failure else TaskStatus.SUCCESS
                message = f"条件序列任务完成，{failed_count} 个子任务失败"
            
            return TaskResult(status, message, {"results": results})
    
    def _handle_interrupts(self, automation_tool: GameAutomationTool) -> Optional[TaskResult]:
        """处理中断事件"""
        for handler in self.interrupt_handlers:
            try:
                # 尝试执行中断处理
                result = handler.run(automation_tool)
                if result.status == TaskStatus.SUCCESS:
                    self.logger.info(f"中断处理成功: {handler.name}")
                    return result
            except Exception as e:
                self.logger.warning(f"中断处理异常: {handler.name}, {e}")
        
        return None


class ParallelMonitorTask(BaseTask):
    """并行监控任务 - 同时监控多个条件并执行相应的处理"""
    
    def __init__(self, name: str, description: str = "", **kwargs):
        super().__init__(name, description, **kwargs)
        self.monitors: List[Dict[str, Any]] = []  # 监控项列表
    
    def add_monitor(self, 
                   name: str,
                   condition: Callable[[GameAutomationTool], bool],
                   handler: BaseTask,
                   priority: int = 0,
                   continuous: bool = True):
        """添加监控项
        
        Args:
            name: 监控项名称
            condition: 检查条件函数
            handler: 处理任务
            priority: 优先级（数值越大优先级越高）
            continuous: 是否持续监控
        """
        self.monitors.append({
            "name": name,
            "condition": condition,
            "handler": handler,
            "priority": priority,
            "continuous": continuous,
            "triggered": False
        })
        
        # 按优先级排序
        self.monitors.sort(key=lambda x: x["priority"], reverse=True)
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行并行监控"""
        check_interval = self.get_config("check_interval", 0.5)
        max_duration = self.get_config("max_duration", self.timeout)
        
        start_time = time.time()
        triggered_monitors = []
        
        while time.time() - start_time < max_duration:
            # 检查所有监控项
            for monitor in self.monitors:
                # 跳过已触发且非持续监控的项
                if monitor["triggered"] and not monitor["continuous"]:
                    continue
                
                # 检查条件
                if monitor["condition"](automation_tool):
                    self.logger.info(f"监控项触发: {monitor['name']}")
                    
                    # 执行处理任务
                    handler_result = monitor["handler"].run(automation_tool)
                    
                    if handler_result.status == TaskStatus.SUCCESS:
                        monitor["triggered"] = True
                        triggered_monitors.append({
                            "name": monitor["name"],
                            "result": handler_result
                        })
                        
                        # 如果是高优先级的关键监控，可能需要中断其他监控
                        if monitor["priority"] >= 100:
                            return TaskResult(
                                TaskStatus.SUCCESS,
                                f"关键监控项触发: {monitor['name']}",
                                {"triggered_monitors": triggered_monitors}
                            )
            
            time.sleep(check_interval)
        
        # 返回结果
        if triggered_monitors:
            return TaskResult(
                TaskStatus.SUCCESS,
                f"监控完成，触发了 {len(triggered_monitors)} 个监控项",
                {"triggered_monitors": triggered_monitors}
            )
        else:
            return TaskResult(TaskStatus.TIMEOUT, "监控超时，未触发任何监控项")


class PopupHandlerTask(BaseTask):
    """弹窗处理任务 - 检测并关闭各种弹出窗口"""
    
    def __init__(self, name: str, popup_templates: List[str], description: str = "", **kwargs):
        super().__init__(name, description, **kwargs)
        self.popup_templates = popup_templates
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行弹窗检测和关闭"""
        threshold = self.get_config("threshold", 0.8)
        close_buttons = self.get_config("close_buttons", [
            "templates/popup/close_button.png",
            "templates/popup/cancel_button.png", 
            "templates/popup/ok_button.png",
            "templates/popup/confirm_button.png"
        ])
        
        # 检测所有可能的弹窗模板
        for template_path in self.popup_templates:
            result = automation_tool.find_template(template_path, threshold=threshold)
            if result:
                self.logger.info(f"检测到弹窗: {template_path}")
                
                # 尝试找到关闭按钮并点击
                for close_btn in close_buttons:
                    if automation_tool.find_and_click(close_btn, threshold=threshold):
                        self.logger.info(f"成功关闭弹窗: {close_btn}")
                        return TaskResult(
                            TaskStatus.SUCCESS, 
                            f"关闭弹窗成功: {template_path}",
                            {"closed_popup": template_path, "close_button": close_btn}
                        )
                
                # 如果找不到关闭按钮，记录警告但不认为是失败
                self.logger.warning(f"无法找到关闭按钮，弹窗: {template_path}")
                return TaskResult(
                    TaskStatus.SUCCESS,
                    f"检测到弹窗但无法关闭: {template_path}",
                    {"detected_popup": template_path}
                )
        
        # 没有检测到弹窗
        return TaskResult(TaskStatus.FAILED, "未检测到任何弹窗")


# 高级登录任务构建器
def create_advanced_login_task(task_config: Dict[str, Any]) -> ConditionalSequenceTask:
    """创建高级登录任务 - 支持弹窗处理和并发监控"""
    
    name = task_config.get("name", "高级登录任务")
    description = task_config.get("description", "支持弹窗处理的智能登录任务")
    timeout = task_config.get("timeout", 300.0)
    enabled = task_config.get("enabled", True)
    parameters = task_config.get("parameters", {})
    
    # 获取模板配置
    templates = parameters.get("templates", {})
    login_button = templates.get("login_button", "templates/Login/login_button.png")
    main_menu = templates.get("main_menu", "templates/Login/main_menu_indicator.png")
    
    # 弹窗模板配置
    popup_templates = parameters.get("popup_templates", [
        "templates/popup/notification.png",
        "templates/popup/update_notice.png",
        "templates/popup/event_notice.png",
        "templates/popup/maintenance_notice.png"
    ])
    
    # 创建高级登录任务
    login_task = ConditionalSequenceTask(name, description, timeout=timeout)
    login_task.enabled = enabled
    
    # 配置任务参数
    login_task.set_config({
        "check_interrupts": True,
        "interrupt_check_interval": 0.5,
        "stop_on_failure": True,
        **parameters
    })
    
    # 1. 创建弹窗处理器作为中断处理
    popup_handler = PopupHandlerTask("弹窗处理器", popup_templates)
    popup_handler.set_config({
        "threshold": parameters.get("popup_threshold", 0.8)
    })
    login_task.add_interrupt_handler(popup_handler)
    
    # 2. 添加等待登录按钮的子任务
    from core.task_system import WaitForTemplateTask
    wait_login_task = WaitForTemplateTask("等待登录按钮", login_button)
    wait_login_task.set_config({
        "wait_timeout": parameters.get("login_button_timeout", 60.0),
        "threshold": parameters.get("login_button_threshold", 0.85),
        "check_interval": 0.5
    })
    login_task.add_subtask(wait_login_task)
    
    # 3. 添加点击登录按钮的子任务
    from core.task_system import TemplateClickTask
    click_login_task = TemplateClickTask("点击登录按钮", login_button)
    click_login_task.set_config({
        "threshold": parameters.get("login_button_threshold", 0.85),
        "max_attempts": parameters.get("login_attempts", 3),
        "attempt_interval": 1.0
    })
    login_task.add_subtask(click_login_task)
    
    # 4. 添加等待主菜单的子任务
    wait_main_menu_task = WaitForTemplateTask("等待主菜单", main_menu)
    wait_main_menu_task.set_config({
        "wait_timeout": parameters.get("main_menu_timeout", 30.0),
        "threshold": parameters.get("main_menu_threshold", 0.85),
        "check_interval": 0.5
    })
    login_task.add_subtask(wait_main_menu_task)
    
    return login_task


def create_monitoring_login_task(task_config: Dict[str, Any]) -> ParallelMonitorTask:
    """创建监控式登录任务 - 并行监控多个条件"""
    
    name = task_config.get("name", "监控式登录任务")
    description = task_config.get("description", "并行监控登录状态和弹窗的登录任务")
    timeout = task_config.get("timeout", 300.0)
    enabled = task_config.get("enabled", True)
    parameters = task_config.get("parameters", {})
    
    # 创建并行监控任务
    monitor_task = ParallelMonitorTask(name, description, timeout=timeout)
    monitor_task.enabled = enabled
    
    # 配置监控参数
    monitor_task.set_config({
        "check_interval": parameters.get("check_interval", 0.5),
        "max_duration": timeout,
        **parameters
    })
    
    # 获取模板配置
    templates = parameters.get("templates", {})
    login_button = templates.get("login_button", "templates/Login/login_button.png")
    main_menu = templates.get("main_menu", "templates/Login/main_menu_indicator.png")
    popup_templates = parameters.get("popup_templates", [])
    
    # 1. 添加登录按钮监控
    def check_login_button(tool: GameAutomationTool) -> bool:
        return tool.find_template(login_button, threshold=0.85) is not None
    
    from core.task_system import TemplateClickTask
    login_handler = TemplateClickTask("执行登录点击", login_button)
    
    monitor_task.add_monitor(
        name="登录按钮监控",
        condition=check_login_button,
        handler=login_handler,
        priority=50,
        continuous=False  # 只执行一次
    )
    
    # 2. 添加弹窗监控
    def check_popups(tool: GameAutomationTool) -> bool:
        for popup_template in popup_templates:
            if tool.find_template(popup_template, threshold=0.8):
                return True
        return False
    
    popup_handler = PopupHandlerTask("处理弹出窗口", popup_templates)
    
    monitor_task.add_monitor(
        name="弹窗监控",
        condition=check_popups,
        handler=popup_handler,
        priority=100,  # 高优先级
        continuous=True  # 持续监控
    )
    
    # 3. 添加主菜单监控（作为成功条件）
    def check_main_menu(tool: GameAutomationTool) -> bool:
        return tool.find_template(main_menu, threshold=0.85) is not None
    
    from core.task_system import CustomTask
    success_handler = CustomTask(
        "登录成功处理",
        lambda tool: TaskResult(TaskStatus.SUCCESS, "检测到主菜单，登录成功")
    )
    
    monitor_task.add_monitor(
        name="主菜单监控",
        condition=check_main_menu,
        handler=success_handler,
        priority=200,  # 最高优先级
        continuous=False
    )
    
    return monitor_task


# 行为树登录任务构建器
def create_behavior_tree_login_task(task_config: Dict[str, Any]) -> BehaviorTreeTask:
    """创建基于行为树的登录任务"""
    
    name = task_config.get("name", "行为树登录任务")
    description = task_config.get("description", "基于行为树的高级登录任务")
    timeout = task_config.get("timeout", 300.0)
    enabled = task_config.get("enabled", True)
    parameters = task_config.get("parameters", {})
    
    # 构建默认的行为树配置
    templates = parameters.get("templates", {})
    login_button = templates.get("login_button", "Login/login_button.png")
    main_menu = templates.get("main_menu", "Login/main_menu_indicator.png")
    popup_templates = parameters.get("popup_templates", [
        "popup/notification.png",
        "popup/update_notice.png"
    ])
    
    # 创建行为树配置
    behavior_tree_config = {
        "name": "登录行为树",
        "root": {
            "type": "sequence",
            "name": "登录流程",
            "children": [
                {
                    "type": "timeout",
                    "name": "加载阶段超时控制",
                    "timeout": parameters.get("loading_timeout", 60.0),
                    "child": {
                        "type": "parallel",
                        "name": "加载阶段监控",
                        "success_policy": "any",
                        "children": [
                            {
                                "type": "wait_template",
                                "name": "等待登录按钮",
                                "template_path": login_button,
                                "threshold": parameters.get("login_button_threshold", 0.85)
                            },
                            {
                                "type": "action",
                                "name": "弹窗监控",
                                "action": "close_popup",
                                "params": {
                                    "popup_templates": popup_templates,
                                    "threshold": parameters.get("popup_threshold", 0.8)
                                }
                            }
                        ]
                    }
                },
                {
                    "type": "retry",
                    "name": "登录按钮点击重试",
                    "max_retries": parameters.get("login_attempts", 3),
                    "child": {
                        "type": "click_template",
                        "name": "点击登录按钮",
                        "template_path": login_button,
                        "threshold": parameters.get("login_button_threshold", 0.85)
                    }
                },
                {
                    "type": "timeout",
                    "name": "主菜单等待超时",
                    "timeout": parameters.get("main_menu_timeout", 30.0),
                    "child": {
                        "type": "wait_template",
                        "name": "等待主菜单",
                        "template_path": main_menu,
                        "threshold": parameters.get("main_menu_threshold", 0.85)
                    }
                }
            ]
        }
    }
    
    # 创建行为树任务
    bt_task = BehaviorTreeTask(
        name, 
        behavior_tree_config, 
        description, 
        timeout=timeout,
        template_dir=parameters.get("template_dir", "templates")
    )
    bt_task.enabled = enabled
    bt_task.set_config({
        "tree_timeout": timeout,
        "tick_interval": parameters.get("tick_interval", 0.1),
        **parameters
    })
    
    return bt_task