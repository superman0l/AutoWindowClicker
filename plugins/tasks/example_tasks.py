"""
示例任务插件
演示如何通过插件机制扩展新的任务类型
"""

import time
import random
from typing import Dict, Any
from pathlib import Path

from core.automation_tool import GameAutomationTool
from core.task_system import BaseTask, TaskResult, TaskStatus, SequenceTask


class WaitTask(BaseTask):
    """等待任务 - 简单的延时任务"""
    
    TASK_TYPE = "wait"  # 任务类型标识
    
    def __init__(self, name: str, wait_time: float = 1.0, **kwargs):
        super().__init__(name, **kwargs)
        self.wait_time = wait_time
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行等待"""
        wait_time = self.get_config("wait_time", self.wait_time)
        random_range = self.get_config("random_range", 0.0)
        
        # 添加随机变化
        if random_range > 0:
            actual_wait = wait_time + random.uniform(-random_range, random_range)
            actual_wait = max(0.1, actual_wait)  # 确保最少等待0.1秒
        else:
            actual_wait = wait_time
        
        self.logger.info(f"等待 {actual_wait:.1f} 秒")
        time.sleep(actual_wait)
        
        return TaskResult(TaskStatus.SUCCESS, f"等待完成 ({actual_wait:.1f}s)")


class MultiClickTask(BaseTask):
    """多次点击任务 - 对同一模板进行多次点击"""
    
    TASK_TYPE = "multi_click"
    
    def __init__(self, name: str, template_path: str, **kwargs):
        super().__init__(name, **kwargs)
        self.template_path = template_path
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行多次点击"""
        click_count = self.get_config("click_count", 3)
        click_interval = self.get_config("click_interval", 1.0)
        threshold = self.get_config("threshold", 0.85)
        max_attempts = self.get_config("max_attempts", 5)
        
        successful_clicks = 0
        
        for i in range(click_count):
            self.logger.info(f"执行第 {i+1}/{click_count} 次点击")
            
            # 尝试多次找到并点击
            clicked = False
            for attempt in range(max_attempts):
                if automation_tool.find_and_click(
                    self.template_path,
                    threshold=threshold
                ):
                    clicked = True
                    successful_clicks += 1
                    break
                
                if attempt < max_attempts - 1:
                    time.sleep(0.5)  # 短暂等待后重试
            
            if not clicked:
                self.logger.warning(f"第 {i+1} 次点击失败")
            
            # 点击间隔
            if i < click_count - 1:
                time.sleep(click_interval)
        
        if successful_clicks > 0:
            return TaskResult(
                TaskStatus.SUCCESS,
                f"成功点击 {successful_clicks}/{click_count} 次"
            )
        else:
            return TaskResult(
                TaskStatus.FAILED,
                f"所有点击都失败了 (0/{click_count})"
            )


class ConditionalTask(BaseTask):
    """条件任务 - 根据是否找到模板执行不同的子任务"""
    
    TASK_TYPE = "conditional"
    
    def __init__(self, name: str, **kwargs):
        super().__init__(name, **kwargs)
        self.condition_template = None
        self.true_tasks = []
        self.false_tasks = []
    
    def execute(self, automation_tool: GameAutomationTool) -> TaskResult:
        """执行条件判断"""
        condition_template = self.get_config("condition_template")
        threshold = self.get_config("threshold", 0.85)
        
        if not condition_template:
            return TaskResult(TaskStatus.FAILED, "缺少条件模板配置")
        
        # 检查条件
        condition_result = automation_tool.find_template(
            condition_template,
            threshold=threshold
        )
        
        condition_met = condition_result is not None
        self.logger.info(f"条件检查结果: {'满足' if condition_met else '不满足'}")
        
        # 根据条件执行相应的任务
        # 注意: 这里简化处理，实际项目中可能需要更复杂的子任务管理
        if condition_met:
            message = "条件满足，执行True分支"
            # 这里可以添加执行true_tasks的逻辑
        else:
            message = "条件不满足，执行False分支"
            # 这里可以添加执行false_tasks的逻辑
        
        return TaskResult(TaskStatus.SUCCESS, message)


def build_farming_task(task_config: Dict[str, Any], template_dir: Path):
    """农场任务构建器示例"""
    task_name = task_config.get("name", "农场任务")
    description = task_config.get("description", "自动农场操作")
    timeout = task_config.get("timeout", 600.0)
    enabled = task_config.get("enabled", True)
    parameters = task_config.get("parameters", {})
    
    # 获取配置
    templates = parameters.get("templates", {})
    farm_cycles = parameters.get("farm_cycles", 3)
    
    # 创建序列任务
    sequence_task = SequenceTask(task_name, description, timeout=timeout)
    sequence_task.enabled = enabled
    
    # 添加子任务配置
    subtasks = [
        {
            "type": "wait_template",
            "name": "等待农场页面",
            "parameters": {
                "template_path": templates.get("farm_page", "farm_page.png"),
                "wait_timeout": 30.0
            }
        }
    ]
    
    # 添加多个农场循环
    for i in range(farm_cycles):
        subtasks.extend([
            {
                "type": "template_click",
                "name": f"开始农场_{i+1}",
                "parameters": {
                    "template_path": templates.get("start_farm", "start_farm_button.png"),
                    "max_attempts": 3
                }
            },
            {
                "type": "wait",
                "name": f"等待农场完成_{i+1}",
                "parameters": {
                    "wait_time": parameters.get("farm_duration", 30.0),
                    "random_range": 5.0
                }
            },
            {
                "type": "template_click",
                "name": f"收获农场_{i+1}",
                "parameters": {
                    "template_path": templates.get("harvest", "harvest_button.png"),
                    "max_attempts": 3
                }
            }
        ])
    
    # 使用任务工厂创建子任务
    from core.task_factory import get_task_factory
    task_factory = get_task_factory()
    
    for subtask_config in subtasks:
        subtask = task_factory.create_task(subtask_config, template_dir)
        if subtask:
            sequence_task.add_subtask(subtask)
    
    sequence_task.set_config(parameters)
    return sequence_task

# 标记为任务构建器
build_farming_task.TASK_BUILDER = "farming_sequence"