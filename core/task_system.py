"""
任务系统模块
定义和管理各种自动化任务，如登录、签到等
"""

import time
import logging
from abc import ABC, abstractmethod
from enum import Enum
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass

from core.automation_tool import GameAutomationTool


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"      # 等待执行
    RUNNING = "running"      # 正在执行
    SUCCESS = "success"      # 执行成功
    FAILED = "failed"        # 执行失败
    TIMEOUT = "timeout"      # 执行超时
    CANCELLED = "cancelled"  # 已取消


@dataclass
class TaskResult:
    """任务执行结果"""
    status: TaskStatus
    message: str = ""
    data: Any = None
    execution_time: float = 0.0


class BaseTask(ABC):
    """基础任务类"""
    
    def __init__(self, name: str, description: str = "", timeout: float = 300.0):
        self.name = name
        self.description = description
        self.timeout = timeout
        self.enabled = True
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        
        # 任务状态
        self.status = TaskStatus.PENDING
        self.start_time = 0.0
        self.end_time = 0.0
        self.result: Optional[TaskResult] = None
        
        # 依赖任务
        self.dependencies: List[str] = []
        
        # 配置参数
        self.config: Dict[str, Any] = {}
    
    def set_config(self, config: Dict[str, Any]):
        """设置任务配置"""
        self.config.update(config)
    
    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置参数"""
        return self.config.get(key, default)
    
    @abstractmethod
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行任务 - 子类必须实现"""
        pass
    
    def pre_execute(self, automation_tool: GameAutomationTool) -> bool:
        """任务执行前的准备工作"""
        return True
    
    def post_execute(self, automation_tool: GameAutomationTool, result: TaskResult):
        """任务执行后的清理工作"""
        pass
    
    def run(self, automation_tool: GameAutomationTool) -> TaskResult:
        """运行任务"""
        if not self.enabled:
            return TaskResult(TaskStatus.CANCELLED, "任务已禁用")
        
        self.status = TaskStatus.RUNNING
        self.start_time = time.time()
        
        try:
            # 检查窗口可用性
            if not automation_tool.is_window_available():
                return TaskResult(TaskStatus.FAILED, "目标窗口不可用")
            
            # 执行前准备
            if not self.pre_execute(automation_tool):
                return TaskResult(TaskStatus.FAILED, "任务预处理失败")
            
            # 执行任务主逻辑
            self.logger.info(f"开始执行任务: {self.name}")
            result = self.execute(automation_tool)
            
            # 检查超时
            if time.time() - self.start_time > self.timeout:
                result = TaskResult(TaskStatus.TIMEOUT, f"任务执行超时 ({self.timeout}s)")
            
            self.status = result.status
            self.result = result
            result.execution_time = time.time() - self.start_time
            
            # 执行后处理
            self.post_execute(automation_tool, result)
            
            self.logger.info(f"任务完成: {self.name}, 状态: {result.status.value}, 耗时: {result.execution_time:.2f}s")
            return result
            
        except Exception as e:
            self.logger.error(f"任务执行异常: {self.name}, 错误: {e}")
            result = TaskResult(TaskStatus.FAILED, f"任务执行异常: {str(e)}")
            self.status = result.status
            self.result = result
            return result
        finally:
            self.end_time = time.time()


class TemplateClickTask(BaseTask):
    """模板点击任务"""
    
    def __init__(self, name: str, template_path: str, description: str = "", **kwargs):
        super().__init__(name, description, **kwargs)
        self.template_path = template_path
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行模板点击"""
        threshold = self.get_config("threshold", 0.85)
        max_attempts = self.get_config("max_attempts", 3)
        attempt_interval = self.get_config("attempt_interval", 1.0)
        region = self.get_config("region", None)
        hold_time = self.get_config("hold_time", None)
        post_delay = self.get_config("post_delay", None)
        
        for attempt in range(max_attempts):
            if automation_tool.find_and_click(
                self.template_path,
                threshold=threshold,
                region=region,
                hold_time=hold_time,
                post_delay=post_delay
            ):
                return TaskResult(TaskStatus.SUCCESS, f"成功点击模板: {self.template_path}")
            
            if attempt < max_attempts - 1:
                time.sleep(attempt_interval)
        
        return TaskResult(TaskStatus.FAILED, f"未能找到或点击模板: {self.template_path}")


class WaitForTemplateTask(BaseTask):
    """等待模板出现任务"""
    
    def __init__(self, name: str, template_path: str, description: str = "", **kwargs):
        super().__init__(name, description, **kwargs)
        self.template_path = template_path
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """等待模板出现"""
        wait_timeout = self.get_config("wait_timeout", 30.0)
        threshold = self.get_config("threshold", 0.85)
        check_interval = self.get_config("check_interval", 0.5)
        
        if automation_tool.wait_for_template(
            self.template_path,
            timeout=wait_timeout,
            threshold=threshold,
            check_interval=check_interval
        ):
            return TaskResult(TaskStatus.SUCCESS, f"模板出现: {self.template_path}")
        else:
            return TaskResult(TaskStatus.TIMEOUT, f"等待模板超时: {self.template_path}")


class SequenceTask(BaseTask):
    """序列任务 - 按顺序执行多个子任务"""
    
    def __init__(self, name: str, description: str = "", **kwargs):
        super().__init__(name, description, **kwargs)
        self.subtasks: List[BaseTask] = []
    
    def add_subtask(self, task: BaseTask):
        """添加子任务"""
        self.subtasks.append(task)
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行序列任务"""
        stop_on_failure = self.get_config("stop_on_failure", True)
        results = []
        
        for i, task in enumerate(self.subtasks):
            self.logger.info(f"执行子任务 {i+1}/{len(self.subtasks)}: {task.name}")
            result = task.run(automation_tool)
            results.append(result)
            
            # 检查子任务是否失败或超时 - 这两种情况都应该导致序列任务失败
            if (result.status in [TaskStatus.FAILED, TaskStatus.TIMEOUT]) and stop_on_failure:
                status = TaskStatus.TIMEOUT if result.status == TaskStatus.TIMEOUT else TaskStatus.FAILED
                status_text = "超时" if result.status == TaskStatus.TIMEOUT else "失败"
                return TaskResult(
                    status,
                    f"序列任务在子任务 '{task.name}' 处{status_text}",
                    {"completed_tasks": i, "results": results}
                )
        
        # 检查整体结果 - 包括失败和超时的任务
        failed_count = sum(1 for r in results if r.status in [TaskStatus.FAILED, TaskStatus.TIMEOUT])
        timeout_count = sum(1 for r in results if r.status == TaskStatus.TIMEOUT)
        
        if failed_count == 0:
            return TaskResult(TaskStatus.SUCCESS, f"序列任务全部完成", {"results": results})
        else:
            # 如果有超时任务，优先返回超时状态
            if timeout_count > 0:
                status = TaskStatus.TIMEOUT if stop_on_failure else TaskStatus.SUCCESS
                message = f"序列任务完成，{timeout_count} 个子任务超时，{failed_count - timeout_count} 个子任务失败"
            else:
                status = TaskStatus.FAILED if stop_on_failure else TaskStatus.SUCCESS
                message = f"序列任务完成，{failed_count} 个子任务失败"
            
            return TaskResult(status, message, {"results": results})


class LoginTask(SequenceTask):
    """登录任务"""
    
    def __init__(self, **kwargs):
        super().__init__("登录任务", "自动执行游戏登录流程", **kwargs)
        self._setup_subtasks()
    
    def _setup_subtasks(self):
        """设置登录子任务"""
        # 等待登录页面
        self.add_subtask(WaitForTemplateTask(
            "等待登录页面",
            "templates/login_page_indicator.png"
        ))
        
        # 点击登录按钮
        self.add_subtask(TemplateClickTask(
            "点击登录按钮", 
            "templates/login_button.png"
        ))
        
        # 等待进入主页面
        self.add_subtask(WaitForTemplateTask(
            "等待主页面",
            "templates/main_menu_indicator.png"
        ))


class CheckinTask(SequenceTask):
    """签到任务"""
    
    def __init__(self, **kwargs):
        super().__init__("签到任务", "自动执行每日签到", **kwargs)
        self._setup_subtasks()
    
    def _setup_subtasks(self):
        """设置签到子任务"""
        # 确保在主页面
        self.add_subtask(WaitForTemplateTask(
            "确认主页面",
            "templates/main_menu_indicator.png"
        ))
        
        # 点击签到按钮/图标
        self.add_subtask(TemplateClickTask(
            "点击签到入口", 
            "templates/checkin_entry.png"
        ))
        
        # 等待签到页面
        self.add_subtask(WaitForTemplateTask(
            "等待签到页面",
            "templates/checkin_page_indicator.png"
        ))
        
        # 点击签到确认按钮
        self.add_subtask(TemplateClickTask(
            "点击签到确认", 
            "templates/checkin_confirm_button.png"
        ))
        
        # 等待签到完成提示
        self.add_subtask(WaitForTemplateTask(
            "等待签到完成",
            "templates/checkin_success_indicator.png"
        ))


class CustomTask(BaseTask):
    """自定义任务"""
    
    def __init__(self, name: str, execute_func: Callable[[GameAutomationTool], TaskResult], **kwargs):
        super().__init__(name, **kwargs)
        self.execute_func = execute_func
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行自定义函数"""
        return self.execute_func(automation_tool)


class TaskManager:
    """任务管理器"""
    
    def __init__(self):
        self.tasks: Dict[str, BaseTask] = {}
        self.task_order: List[str] = []
        self.logger = logging.getLogger(__name__)
        
        # 运行状态
        self.is_running = False
        self.current_task: Optional[str] = None
        
        # 统计信息
        self.execution_history: List[Dict[str, Any]] = []
    
    def register_task(self, task: BaseTask):
        """注册任务"""
        self.tasks[task.name] = task
        if task.name not in self.task_order:
            self.task_order.append(task.name)
        self.logger.info(f"注册任务: {task.name}")
    
    def remove_task(self, task_name: str):
        """移除任务"""
        if task_name in self.tasks:
            del self.tasks[task_name]
            if task_name in self.task_order:
                self.task_order.remove(task_name)
            self.logger.info(f"移除任务: {task_name}")
    
    def enable_task(self, task_name: str, enabled: bool = True):
        """启用/禁用任务"""
        if task_name in self.tasks:
            self.tasks[task_name].enabled = enabled
            status = "启用" if enabled else "禁用"
            self.logger.info(f"{status}任务: {task_name}")
    
    def get_task(self, task_name: str) -> Optional[BaseTask]:
        """获取任务"""
        return self.tasks.get(task_name)
    
    def get_enabled_tasks(self) -> List[BaseTask]:
        """获取所有启用的任务"""
        return [task for task in self.tasks.values() if task.enabled]
    
    def check_dependencies(self, task: BaseTask) -> bool:
        """检查任务依赖"""
        for dep_name in task.dependencies:
            dep_task = self.get_task(dep_name)
            if not dep_task or dep_task.status != TaskStatus.SUCCESS:
                self.logger.warning(f"任务 {task.name} 的依赖 {dep_name} 未满足")
                return False
        return True
    
    def execute_task(self, task_name: str, automation_tool: GameAutomationTool) -> Optional[TaskResult]:
        """执行单个任务"""
        task = self.get_task(task_name)
        if not task:
            self.logger.error(f"任务不存在: {task_name}")
            return None
        
        if not task.enabled:
            self.logger.info(f"任务已禁用: {task_name}")
            return TaskResult(TaskStatus.CANCELLED, "任务已禁用")
        
        if not self.check_dependencies(task):
            return TaskResult(TaskStatus.FAILED, "任务依赖未满足")
        
        self.current_task = task_name
        result = task.run(automation_tool)
        self.current_task = None
        
        # 记录执行历史
        self.execution_history.append({
            "task_name": task_name,
            "result": result,
            "timestamp": time.time()
        })
        
        return result
    
    def execute_all_tasks(self, automation_tool: GameAutomationTool) -> Dict[str, TaskResult]:
        """执行所有启用的任务"""
        results = {}
        self.is_running = True
        
        try:
            for task_name in self.task_order:
                if not self.is_running:  # 支持中途停止
                    break
                
                task = self.get_task(task_name)
                if task and task.enabled:
                    result = self.execute_task(task_name, automation_tool)
                    results[task_name] = result
                    
                    # 可以根据配置决定是否在失败时停止
                    if result and result.status == TaskStatus.FAILED:
                        stop_on_failure = getattr(task, 'stop_on_failure', False)
                        if stop_on_failure:
                            self.logger.warning(f"任务失败，停止执行: {task_name}")
                            break
        
        finally:
            self.is_running = False
            self.current_task = None
        
        return results
    
    def stop_execution(self):
        """停止任务执行"""
        self.is_running = False
        self.logger.info("停止任务执行")
    
    def get_task_status_summary(self) -> Dict[str, Any]:
        """获取任务状态摘要"""
        enabled_count = len(self.get_enabled_tasks())
        total_count = len(self.tasks)
        
        status_counts = {}
        for task in self.tasks.values():
            status = task.status.value
            status_counts[status] = status_counts.get(status, 0) + 1
        
        return {
            "total_tasks": total_count,
            "enabled_tasks": enabled_count,
            "status_counts": status_counts,
            "is_running": self.is_running,
            "current_task": self.current_task
        }