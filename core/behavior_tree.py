"""
行为树模块
实现基于行为树的复杂任务执行逻辑
"""

import time
import logging
from abc import ABC, abstractmethod
from enum import Enum
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass

from core.automation_tool import GameAutomationTool
from core.task_system import TaskStatus, TaskResult


class BehaviorNodeStatus(Enum):
    """行为节点状态"""
    SUCCESS = "success"      # 成功
    FAILURE = "failure"      # 失败
    RUNNING = "running"      # 运行中
    INVALID = "invalid"      # 无效


@dataclass
class BehaviorContext:
    """行为树执行上下文"""
    automation_tool: GameAutomationTool
    blackboard: Dict[str, Any]  # 黑板数据
    start_time: float
    timeout: float = 300.0
    
    def is_timeout(self) -> bool:
        return time.time() - self.start_time > self.timeout
    
    def get_data(self, key: str, default: Any = None) -> Any:
        return self.blackboard.get(key, default)
    
    def set_data(self, key: str, value: Any):
        self.blackboard[key] = value


class BehaviorNode(ABC):
    """行为树节点基类"""
    
    def __init__(self, name: str):
        self.name = name
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self.status = BehaviorNodeStatus.INVALID
    
    @abstractmethod
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        """执行节点逻辑"""
        pass
    
    def reset(self):
        """重置节点状态"""
        self.status = BehaviorNodeStatus.INVALID


class CompositeNode(BehaviorNode):
    """复合节点基类"""
    
    def __init__(self, name: str):
        super().__init__(name)
        self.children: List[BehaviorNode] = []
    
    def add_child(self, child: BehaviorNode):
        self.children.append(child)
    
    def reset(self):
        super().reset()
        for child in self.children:
            child.reset()


class SequenceNode(CompositeNode):
    """序列节点 - 所有子节点都成功才成功"""
    
    def __init__(self, name: str):
        super().__init__(name)
        self.current_index = 0
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        while self.current_index < len(self.children):
            child = self.children[self.current_index]
            status = child.tick(context)
            
            if status == BehaviorNodeStatus.SUCCESS:
                self.current_index += 1
                continue
            elif status == BehaviorNodeStatus.FAILURE:
                self.reset()
                return BehaviorNodeStatus.FAILURE
            elif status == BehaviorNodeStatus.RUNNING:
                return BehaviorNodeStatus.RUNNING
        
        # 所有子节点都成功
        self.reset()
        return BehaviorNodeStatus.SUCCESS
    
    def reset(self):
        super().reset()
        self.current_index = 0


class SelectorNode(CompositeNode):
    """选择节点 - 任一子节点成功就成功"""
    
    def __init__(self, name: str):
        super().__init__(name)
        self.current_index = 0
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        while self.current_index < len(self.children):
            child = self.children[self.current_index]
            status = child.tick(context)
            
            if status == BehaviorNodeStatus.SUCCESS:
                self.reset()
                return BehaviorNodeStatus.SUCCESS
            elif status == BehaviorNodeStatus.FAILURE:
                self.current_index += 1
                continue
            elif status == BehaviorNodeStatus.RUNNING:
                return BehaviorNodeStatus.RUNNING
        
        # 所有子节点都失败
        self.reset()
        return BehaviorNodeStatus.FAILURE
    
    def reset(self):
        super().reset()
        self.current_index = 0


class ParallelNode(CompositeNode):
    """并行节点 - 同时执行多个子节点"""
    
    def __init__(self, name: str, success_policy: str = "all", failure_policy: str = "any"):
        super().__init__(name)
        self.success_policy = success_policy  # "all", "any", "threshold"
        self.failure_policy = failure_policy  # "all", "any", "threshold"
        self.success_threshold = 1
        self.failure_threshold = 1
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        success_count = 0
        failure_count = 0
        running_count = 0
        
        for child in self.children:
            status = child.tick(context)
            
            if status == BehaviorNodeStatus.SUCCESS:
                success_count += 1
            elif status == BehaviorNodeStatus.FAILURE:
                failure_count += 1
            elif status == BehaviorNodeStatus.RUNNING:
                running_count += 1
        
        # 检查失败条件
        if self.failure_policy == "any" and failure_count > 0:
            self.reset()
            return BehaviorNodeStatus.FAILURE
        elif self.failure_policy == "all" and failure_count == len(self.children):
            self.reset()
            return BehaviorNodeStatus.FAILURE
        elif self.failure_policy == "threshold" and failure_count >= self.failure_threshold:
            self.reset()
            return BehaviorNodeStatus.FAILURE
        
        # 检查成功条件
        if self.success_policy == "any" and success_count > 0:
            self.reset()
            return BehaviorNodeStatus.SUCCESS
        elif self.success_policy == "all" and success_count == len(self.children):
            self.reset()
            return BehaviorNodeStatus.SUCCESS
        elif self.success_policy == "threshold" and success_count >= self.success_threshold:
            self.reset()
            return BehaviorNodeStatus.SUCCESS
        
        # 还有节点在运行
        return BehaviorNodeStatus.RUNNING


class DecoratorNode(BehaviorNode):
    """装饰器节点基类"""
    
    def __init__(self, name: str, child: BehaviorNode):
        super().__init__(name)
        self.child = child
    
    def reset(self):
        super().reset()
        self.child.reset()


class RetryNode(DecoratorNode):
    """重试装饰器
    新增功能：
    - retry_delay: 两次尝试之间的等待时间（秒）
    - backoff_factor: 指数退避系数（>=1.0）。第k次重试的等待=retry_delay*backoff^(k-1)
    兼容性：当 retry_delay=0 且 backoff_factor=1.0 时，保持原有“同一tick内可多次立即重试”的行为。
    """
    
    def __init__(self, name: str, child: BehaviorNode, max_retries: int = 3,
                 retry_delay: float = 0.0, backoff_factor: float = 1.0):
        super().__init__(name, child)
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.backoff_factor = backoff_factor if backoff_factor is not None else 1.0
        self.current_retries = 0
        self._in_delay = False
        self._delay_until: float = 0.0
    
    def _current_delay(self) -> float:
        # 第 current_retries 次失败后（从1开始），下一次尝试的等待时间
        if self.retry_delay <= 0:
            return 0.0
        # 第一次失败后等待 retry_delay * backoff^(0)
        k = max(1, self.current_retries)
        return self.retry_delay * (self.backoff_factor ** (k - 1))
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        # 处理重试间隔
        if self._in_delay:
            if time.time() >= self._delay_until:
                self._in_delay = False
                # 间隔结束，开始新一轮尝试前重置子节点
                self.child.reset()
            else:
                return BehaviorNodeStatus.RUNNING
        
        # 当没有设置重试间隔时，保持原来的一次tick内多次尝试的行为
        while True:
            status = self.child.tick(context)
            
            if status == BehaviorNodeStatus.SUCCESS:
                self.reset()
                return BehaviorNodeStatus.SUCCESS
            elif status == BehaviorNodeStatus.RUNNING:
                return BehaviorNodeStatus.RUNNING
            else:  # FAILURE
                self.current_retries += 1
                if self.current_retries > self.max_retries:
                    self.reset()
                    return BehaviorNodeStatus.FAILURE
                
                delay = self._current_delay()
                if delay > 0:
                    # 设置等待间隔，等待到时后再进行下一轮
                    self._in_delay = True
                    self._delay_until = time.time() + delay
                    return BehaviorNodeStatus.RUNNING
                else:
                    # 无间隔：立即在本tick内重试，先重置子节点
                    self.child.reset()
                    continue
    
    def reset(self):
        super().reset()
        self.current_retries = 0
        self._in_delay = False
        self._delay_until = 0.0


class TimeoutNode(DecoratorNode):
    """超时装饰器"""
    
    def __init__(self, name: str, child: BehaviorNode, timeout: float):
        super().__init__(name, child)
        self.timeout = timeout
        self.start_time = 0
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        if self.start_time == 0:
            self.start_time = time.time()
        
        if time.time() - self.start_time > self.timeout:
            self.reset()
            return BehaviorNodeStatus.FAILURE
        
        status = self.child.tick(context)
        
        if status != BehaviorNodeStatus.RUNNING:
            self.reset()
        
        return status
    
    def reset(self):
        super().reset()
        self.start_time = 0


# 叶子节点 - 具体的动作和条件
class ConditionNode(BehaviorNode):
    """条件节点"""
    
    def __init__(self, name: str, condition_func: Callable[[BehaviorContext], bool]):
        super().__init__(name)
        self.condition_func = condition_func
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        if self.condition_func(context):
            return BehaviorNodeStatus.SUCCESS
        else:
            return BehaviorNodeStatus.FAILURE


class ActionNode(BehaviorNode):
    """动作节点"""
    
    def __init__(self, name: str, action_func: Callable[[BehaviorContext], BehaviorNodeStatus]):
        super().__init__(name)
        self.action_func = action_func
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        return self.action_func(context)


class WaitForTemplateNode(BehaviorNode):
    """等待模板节点"""
    
    def __init__(self, name: str, template_path: str, threshold: float = 0.85):
        super().__init__(name)
        self.template_path = template_path
        self.threshold = threshold
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        if context.automation_tool.find_template(self.template_path, threshold=self.threshold):
            return BehaviorNodeStatus.SUCCESS
        else:
            return BehaviorNodeStatus.RUNNING


class ClickTemplateNode(BehaviorNode):
    """点击模板节点"""
    
    def __init__(self, name: str, template_path: str, threshold: float = 0.85,
                 hold_time: Optional[float] = None, post_delay: Optional[float] = None):
        super().__init__(name)
        self.template_path = template_path
        self.threshold = threshold
        self.hold_time = hold_time
        self.post_delay = post_delay
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        clicked = context.automation_tool.find_and_click(
            self.template_path,
            threshold=self.threshold,
            hold_time=self.hold_time,
            post_delay=self.post_delay
        )
        if clicked:
            self.logger.info(f"点击: {self.template_path} (hold_time={self.hold_time}, post_delay={self.post_delay})")
            return BehaviorNodeStatus.SUCCESS
        else:
            self.logger.debug(f"点击失败: {self.template_path} (threshold={self.threshold})")
            return BehaviorNodeStatus.FAILURE


class ClickThenWaitNode(BehaviorNode):
    """组合节点：点击后等待目标页面，失败按间隔重试
    参数：
    - click_template: 点击目标模板路径
    - wait_templates: List[str] 或单一路径，任一命中即成功
    - click_threshold: 点击匹配阈值（默认0.85）
    - wait_threshold: 等待匹配阈值（默认0.85）
    - pre_wait_click_timeout: 点击前等待按钮出现的超时（秒，默认0表示不等待）
    - after_click_delay: 点击后稳定等待（秒，默认0）
    - wait_timeout: 每次尝试中等待页面命中的超时（秒，默认5.0）
    - max_retries: 最大尝试次数（含首次，默认3）
    - retry_delay: 重试间隔（秒，默认0）
    - backoff_factor: 重试退避系数（默认1.0）
    - check_before_click: 在开始时若已命中页面则直接成功（默认True）
    - click_hold_time: 点击按住时间（秒，可选）
    - click_post_delay: 点击后固定延时（秒，可选）
    """
    
    def __init__(
        self,
        name: str,
        click_template: str,
        wait_templates: List[str],
        click_threshold: float = 0.85,
        wait_threshold: float = 0.85,
        pre_wait_click_timeout: float = 0.0,
        after_click_delay: float = 0.0,
        wait_timeout: float = 5.0,
        max_retries: int = 3,
        retry_delay: float = 0.0,
        backoff_factor: float = 1.0,
        check_before_click: bool = True,
        click_hold_time: Optional[float] = None,
        click_post_delay: Optional[float] = None,
    ):
        super().__init__(name)
        self.click_template = click_template
        self.wait_templates = wait_templates or []
        self.click_threshold = click_threshold
        self.wait_threshold = wait_threshold
        self.pre_wait_click_timeout = pre_wait_click_timeout
        self.after_click_delay = after_click_delay
        self.wait_timeout = wait_timeout
        self.max_retries = max(1, max_retries)
        self.retry_delay = max(0.0, retry_delay)
        self.backoff_factor = backoff_factor if backoff_factor is not None else 1.0
        self.check_before_click = check_before_click
        self.click_hold_time = click_hold_time
        self.click_post_delay = click_post_delay
        
        # 状态
        self._phase: str = "init"  # init -> pre_wait -> click -> stabilize -> waiting -> delay
        self._phase_start: float = 0.0
        self._attempt: int = 1
        self._failures: int = 0
        self._delay_until: float = 0.0
    
    def _now(self) -> float:
        return time.time()
    
    def _enter(self, phase: str):
        self._phase = phase
        self._phase_start = self._now()
    
    def _current_delay(self) -> float:
        if self.retry_delay <= 0:
            return 0.0
        k = max(1, self._failures)  # 第k次失败后的等待
        return self.retry_delay * (self.backoff_factor ** (k - 1))
    
    def _any_wait_target_hit(self, context: BehaviorContext) -> bool:
        for tpl in self.wait_templates:
            if context.automation_tool.find_template(tpl, threshold=self.wait_threshold):
                return True
        return False
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        # 初始化阶段：可选“已在目标页则直接成功”
        if self._phase == "init":
            if self.check_before_click and self._any_wait_target_hit(context):
                self.reset()
                return BehaviorNodeStatus.SUCCESS
            # 决定是否先等按钮出现
            if self.pre_wait_click_timeout > 0:
                self._enter("pre_wait")
            else:
                self._enter("click")
            return BehaviorNodeStatus.RUNNING
        
        # 延迟阶段（重试间隔）
        if self._phase == "delay":
            if self._now() >= self._delay_until:
                # 下一轮尝试
                self._attempt += 1
                if self._attempt > self.max_retries:
                    self.reset()
                    return BehaviorNodeStatus.FAILURE
                # 进入下一轮的前置等待或点击
                if self.pre_wait_click_timeout > 0:
                    self._enter("pre_wait")
                else:
                    self._enter("click")
            return BehaviorNodeStatus.RUNNING
        
        # 点击前等待按钮出现（带超时）
        if self._phase == "pre_wait":
            if context.automation_tool.find_template(self.click_template, threshold=self.click_threshold):
                self._enter("click")
                return BehaviorNodeStatus.RUNNING
            if self._now() - self._phase_start >= self.pre_wait_click_timeout:
                # 本轮失败，准备重试/结束
                self._failures += 1
                if self._attempt >= self.max_retries:
                    self.reset()
                    return BehaviorNodeStatus.FAILURE
                delay = self._current_delay()
                if delay > 0:
                    self._delay_until = self._now() + delay
                    self._enter("delay")
                else:
                    # 立即进入下一轮
                    self._attempt += 1
                    if self._attempt > self.max_retries:
                        self.reset()
                        return BehaviorNodeStatus.FAILURE
                    if self.pre_wait_click_timeout > 0:
                        self._enter("pre_wait")
                    else:
                        self._enter("click")
                return BehaviorNodeStatus.RUNNING
            return BehaviorNodeStatus.RUNNING
        
        # 执行点击
        if self._phase == "click":
            if context.automation_tool.find_and_click(
                self.click_template,
                threshold=self.click_threshold,
                hold_time=self.click_hold_time,
                post_delay=self.click_post_delay,
            ):
                self.logger.debug(
                    f"ClickThenWaitNode 点击成功: tpl={self.click_template}, hold_time={self.click_hold_time}, post_delay={self.click_post_delay}"
                )
                if self.after_click_delay > 0:
                    self._enter("stabilize")
                else:
                    self._enter("waiting")
                return BehaviorNodeStatus.RUNNING
            # 点击未成功，视为本轮失败
            self._failures += 1
            self.logger.debug(
                f"ClickThenWaitNode 点击失败: attempt={self._attempt}/{self.max_retries}, failures={self._failures}"
            )
            if self._attempt >= self.max_retries:
                self.reset()
                return BehaviorNodeStatus.FAILURE
            delay = self._current_delay()
            if delay > 0:
                self._delay_until = self._now() + delay
                self._enter("delay")
            else:
                self._attempt += 1
                if self._attempt > self.max_retries:
                    self.reset()
                    return BehaviorNodeStatus.FAILURE
                if self.pre_wait_click_timeout > 0:
                    self._enter("pre_wait")
                else:
                    self._enter("click")
            return BehaviorNodeStatus.RUNNING
        
        # 点击后稳定期
        if self._phase == "stabilize":
            if self._now() - self._phase_start >= self.after_click_delay:
                self._enter("waiting")
            return BehaviorNodeStatus.RUNNING
        
        # 等待页面命中
        if self._phase == "waiting":
            if self._any_wait_target_hit(context):
                self.reset()
                return BehaviorNodeStatus.SUCCESS
            if self._now() - self._phase_start >= self.wait_timeout:
                # 本轮失败
                self._failures += 1
                if self._attempt >= self.max_retries:
                    self.reset()
                    return BehaviorNodeStatus.FAILURE
                delay = self._current_delay()
                if delay > 0:
                    self._delay_until = self._now() + delay
                    self._enter("delay")
                else:
                    self._attempt += 1
                    if self._attempt > self.max_retries:
                        self.reset()
                        return BehaviorNodeStatus.FAILURE
                    if self.pre_wait_click_timeout > 0:
                        self._enter("pre_wait")
                    else:
                        self._enter("click")
                return BehaviorNodeStatus.RUNNING
            return BehaviorNodeStatus.RUNNING
        
        # 兜底
        return BehaviorNodeStatus.RUNNING


class LoopNode(DecoratorNode):
    """循环装饰器 - 持续执行子节点直到满足退出条件"""
    
    def __init__(self, name: str, child: BehaviorNode, 
                 max_iterations: int = -1,  # -1表示无限循环
                 break_on_failure: bool = True):
        super().__init__(name, child)
        self.max_iterations = max_iterations
        self.break_on_failure = break_on_failure
        self.current_iterations = 0
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        while True:
            # 检查最大迭代次数
            if self.max_iterations > 0 and self.current_iterations >= self.max_iterations:
                self.reset()
                return BehaviorNodeStatus.SUCCESS
            
            # 执行子节点
            status = self.child.tick(context)
            self.current_iterations += 1
            
            if status == BehaviorNodeStatus.SUCCESS:
                self.child.reset()  # 重置子节点，准备下次迭代
                continue
            elif status == BehaviorNodeStatus.FAILURE:
                if self.break_on_failure:
                    self.reset()
                    return BehaviorNodeStatus.SUCCESS  # 循环正常结束
                else:
                    self.child.reset()
                    continue
            elif status == BehaviorNodeStatus.RUNNING:
                return BehaviorNodeStatus.RUNNING
        
        self.reset()
        return BehaviorNodeStatus.SUCCESS
    
    def reset(self):
        super().reset()
        self.current_iterations = 0


class WhileNode(DecoratorNode):
    """While循环节点 - 当条件为真时持续执行"""
    
    def __init__(self, name: str, child: BehaviorNode, 
                 condition_func: Callable[[BehaviorContext], bool]):
        super().__init__(name, child)
        self.condition_func = condition_func
        self.iterations = 0
    
    def tick(self, context: BehaviorContext) -> BehaviorNodeStatus:
        while self.condition_func(context):
            status = self.child.tick(context)
            self.iterations += 1
            
            if status == BehaviorNodeStatus.SUCCESS:
                self.child.reset()  # 重置准备下次迭代
                continue
            elif status == BehaviorNodeStatus.FAILURE:
                self.reset()
                return BehaviorNodeStatus.FAILURE
            elif status == BehaviorNodeStatus.RUNNING:
                return BehaviorNodeStatus.RUNNING
        
        # 条件不满足，循环结束
        self.reset()
        return BehaviorNodeStatus.SUCCESS
    
    def reset(self):
        super().reset()
        self.iterations = 0


class BehaviorTree:
    """行为树"""
    
    def __init__(self, name: str, root: BehaviorNode):
        self.name = name
        self.root = root
        self.logger = logging.getLogger(f"{__name__}.BehaviorTree")
        
        # 执行状态
        self.status = BehaviorNodeStatus.INVALID
        self.is_running = False
    
    def run(self, automation_tool: GameAutomationTool, 
            timeout: float = 300.0,
            tick_interval: float = 0.1) -> TaskResult:
        """运行行为树"""
        if self.is_running:
            return TaskResult(TaskStatus.FAILED, "行为树已在运行中")
        
        self.is_running = True
        start_time = time.time()
        
        # 创建执行上下文
        context = BehaviorContext(
            automation_tool=automation_tool,
            blackboard={},
            start_time=start_time,
            timeout=timeout
        )
        
        try:
            while self.is_running:
                # 检查超时
                if context.is_timeout():
                    self.status = BehaviorNodeStatus.FAILURE
                    break
                
                # 执行行为树
                self.status = self.root.tick(context)
                
                # 检查终止条件
                if self.status in [BehaviorNodeStatus.SUCCESS, BehaviorNodeStatus.FAILURE]:
                    break
                
                # 等待下次tick
                time.sleep(tick_interval)
            
            # 转换结果
            if self.status == BehaviorNodeStatus.SUCCESS:
                task_status = TaskStatus.SUCCESS
                message = "行为树执行成功"
            elif context.is_timeout():
                task_status = TaskStatus.TIMEOUT
                message = "行为树执行超时"
            else:
                task_status = TaskStatus.FAILED
                message = "行为树执行失败"
            
            execution_time = time.time() - start_time
            result = TaskResult(task_status, message, context.blackboard, execution_time)
            
            self.logger.info(f"行为树 {self.name} 执行完成: {task_status.value}, 耗时: {execution_time:.2f}s")
            return result
            
        except Exception as e:
            self.logger.error(f"行为树执行异常: {e}")
            return TaskResult(TaskStatus.FAILED, f"行为树执行异常: {str(e)}")
        finally:
            self.is_running = False
            self.root.reset()
    
    def stop(self):
        """停止行为树执行"""
        self.is_running = False
        self.logger.info(f"停止行为树: {self.name}")