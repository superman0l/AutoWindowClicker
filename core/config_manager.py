"""
配置管理模块
负责应用程序的配置加载、保存和管理
"""

import json
import os
import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict
from pathlib import Path


@dataclass
class WindowConfig:
    """窗口配置"""
    title: str = "游戏窗口"
    check_interval: float = 1.0


@dataclass
class TaskConfig:
    """任务配置"""
    name: str
    enabled: bool = True
    timeout: float = 300.0
    parameters: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.parameters is None:
            self.parameters = {}


@dataclass
class AutomationConfig:
    """自动化配置"""
    window: WindowConfig
    tasks: List[TaskConfig]
    template_dir: str = "templates"
    log_level: str = "INFO"
    execution_interval: float = 60.0  # 执行间隔（秒）
    max_retries: int = 3
    
    def __post_init__(self):
        if not isinstance(self.window, WindowConfig):
            self.window = WindowConfig(**self.window)
        
        processed_tasks = []
        for task in self.tasks:
            if not isinstance(task, TaskConfig):
                processed_tasks.append(TaskConfig(**task))
            else:
                processed_tasks.append(task)
        self.tasks = processed_tasks


class ConfigManager:
    """配置管理器"""
    
    def __init__(self, config_dir: str = "config", default_config_file: str = "default_config.json"):
        self.config_dir = Path(config_dir)
        self.config_dir.mkdir(exist_ok=True)
        
        self.logger = logging.getLogger(__name__)
        self.config_file = self.config_dir / "automation_config.json"
        self.default_config_file = self.config_dir / default_config_file
        
        # 当前配置
        self.current_config: Optional[AutomationConfig] = None
        
        # 默认配置
        self.default_config = self._load_default_config()
    
    def _load_default_config(self) -> AutomationConfig:
        """从默认配置文件加载默认配置"""
        if self.default_config_file.exists():
            try:
                with open(self.default_config_file, 'r', encoding='utf-8') as f:
                    config_data = json.load(f)
                
                default_config = AutomationConfig(**config_data)
                self.logger.info(f"成功加载默认配置: {self.default_config_file}")
                return default_config
                
            except Exception as e:
                self.logger.error(f"加载默认配置文件失败: {e}")
                self.logger.info("使用硬编码的后备默认配置")
                return self._create_fallback_default_config()
        else:
            self.logger.warning(f"默认配置文件不存在: {self.default_config_file}")
            self.logger.info("创建默认配置文件")
            
            # 创建默认配置文件
            fallback_config = self._create_fallback_default_config()
            self._save_default_config(fallback_config)
            return fallback_config
    
    def _create_fallback_default_config(self) -> AutomationConfig:
        """创建后备默认配置（用于默认配置文件不存在或损坏时）"""
        return AutomationConfig(
            window=WindowConfig(
                title="游戏窗口",
                check_interval=1.0
            ),
            tasks=[
                TaskConfig(
                    name="基础点击任务",
                    enabled=False,
                    timeout=60.0,
                    parameters={
                        "type": "template_click",
                        "description": "基础模板点击任务",
                        "template_path": "button.png",
                        "threshold": 0.85,
                        "max_attempts": 3
                    }
                )
            ],
            template_dir="templates",
            log_level="INFO",
            execution_interval=300.0,
            max_retries=3
        )
    
    def _save_default_config(self, config: AutomationConfig) -> bool:
        """保存默认配置到文件"""
        try:
            config_data = asdict(config)
            with open(self.default_config_file, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)
            
            self.logger.info(f"成功保存默认配置: {self.default_config_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"保存默认配置失败: {e}")
            return False
    
    def load_config(self) -> AutomationConfig:
        """加载配置 - 从独立的任务配置文件构建完整配置"""
        # 加载全局设置（如果存在）
        global_config = self._load_global_settings()
        
        # 从config目录加载所有任务配置文件
        tasks = self._load_all_task_configs()
        
        # 构建完整配置
        self.current_config = AutomationConfig(
            window=global_config.get('window', WindowConfig()),
            tasks=tasks,
            template_dir=global_config.get('template_dir', 'templates'),
            log_level=global_config.get('log_level', 'INFO'),
            execution_interval=global_config.get('execution_interval', 300.0),
            max_retries=global_config.get('max_retries', 3)
        )
        
        self.logger.info(f"成功加载配置: {len(tasks)} 个任务")
        return self.current_config
    
    def _load_global_settings(self) -> Dict[str, Any]:
        """加载全局设置"""
        global_settings_file = self.config_dir / "global_settings.json"
        
        if global_settings_file.exists():
            try:
                with open(global_settings_file, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
                self.logger.info(f"加载全局设置: {global_settings_file}")
                return settings
            except Exception as e:
                self.logger.error(f"加载全局设置失败: {e}")
        
        # 返回默认全局设置
        default_settings = {
            'window': {
                'title': '游戏窗口',
                'check_interval': 1.0
            },
            'template_dir': 'templates',
            'log_level': 'INFO',
            'execution_interval': 300.0,
            'max_retries': 3
        }
        
        # 如果全局设置文件不存在，创建一个
        if not global_settings_file.exists():
            try:
                with open(global_settings_file, 'w', encoding='utf-8') as f:
                    json.dump(default_settings, f, ensure_ascii=False, indent=2)
                self.logger.info(f"创建默认全局设置文件: {global_settings_file}")
            except Exception as e:
                self.logger.warning(f"无法创建全局设置文件: {e}")
        
        return default_settings
    
    def _load_all_task_configs(self) -> List[TaskConfig]:
        """从config目录加载所有任务配置文件"""
        tasks = []
        
        # 获取所有JSON文件，排除全局设置
        exclude_files = {
            'global_settings.json'
        }
        
        config_files = [f for f in self.config_dir.glob("*.json") 
                       if f.name not in exclude_files]
        
        # 按文件名排序，保证加载顺序一致
        config_files.sort(key=lambda x: x.name)
        
        for config_file in config_files:
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    task_data = json.load(f)
                
                # 验证任务配置的必需字段
                if not isinstance(task_data, dict):
                    self.logger.warning(f"跳过无效配置文件 {config_file.name}: 不是有效的JSON对象")
                    continue
                
                if 'name' not in task_data:
                    self.logger.warning(f"跳过无效配置文件 {config_file.name}: 缺少任务名称")
                    continue
                
                if 'type' not in task_data:
                    self.logger.warning(f"跳过无效配置文件 {config_file.name}: 缺少任务类型")
                    continue
                
                # 创建TaskConfig对象
                task_config = TaskConfig(
                    name=task_data['name'],
                    enabled=task_data.get('enabled', True),
                    timeout=task_data.get('timeout', 300.0),
                    parameters=task_data.get('parameters', {})
                )
                
                # 确保parameters包含type和description
                task_config.parameters['type'] = task_data['type']
                task_config.parameters['description'] = task_data.get('description', '')
                
                # 如果parameters中没有其他配置，直接使用根级别的配置
                if not task_config.parameters.get('behavior_tree') and 'behavior_tree' in task_data:
                    task_config.parameters['behavior_tree'] = task_data['behavior_tree']
                
                tasks.append(task_config)
                self.logger.info(f"加载任务: {task_data['name']} (来源: {config_file.name})")
                
            except json.JSONDecodeError as e:
                self.logger.error(f"JSON解析失败 {config_file.name}: {e}")
            except Exception as e:
                self.logger.error(f"加载任务配置失败 {config_file.name}: {e}")
        
        if not tasks:
            self.logger.warning("未找到任何有效的任务配置文件")
            # 如果没有找到任何任务，返回一个示例任务
            return [TaskConfig(
                name="示例任务",
                enabled=False,
                timeout=60.0,
                parameters={
                    "type": "template_click",
                    "description": "这是一个示例任务，请添加您的任务配置文件到config目录",
                    "template_path": "example.png"
                }
            )]
        
        return tasks

    def save_config(self, config: AutomationConfig) -> bool:
        """保存配置"""
        try:
            config_data = asdict(config)
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)
            
            self.current_config = config
            self.logger.info(f"成功保存配置: {self.config_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"保存配置失败: {e}")
            return False
    
    def get_config(self) -> AutomationConfig:
        """获取当前配置"""
        if self.current_config is None:
            return self.load_config()
        return self.current_config
    
    def update_window_config(self, title: str = None, check_interval: float = None) -> bool:
        """更新窗口配置"""
        config = self.get_config()
        
        if title is not None:
            config.window.title = title
        if check_interval is not None:
            config.window.check_interval = check_interval
        
        return self.save_config(config)
    
    def update_task_config(self, task_name: str, enabled: bool = None, 
                          timeout: float = None, parameters: Dict[str, Any] = None) -> bool:
        """更新任务配置"""
        config = self.get_config()
        
        # 查找任务
        task_config = None
        for task in config.tasks:
            if task.name == task_name:
                task_config = task
                break
        
        if task_config is None:
            # 创建新任务配置
            task_config = TaskConfig(name=task_name)
            config.tasks.append(task_config)
        
        # 更新配置
        if enabled is not None:
            task_config.enabled = enabled
        if timeout is not None:
            task_config.timeout = timeout
        if parameters is not None:
            task_config.parameters.update(parameters)
        
        return self.save_config(config)
    
    def add_task_config(self, task_config: TaskConfig) -> bool:
        """添加任务配置"""
        config = self.get_config()
        
        # 检查是否已存在
        for i, existing_task in enumerate(config.tasks):
            if existing_task.name == task_config.name:
                config.tasks[i] = task_config
                break
        else:
            config.tasks.append(task_config)
        
        return self.save_config(config)
    
    def remove_task_config(self, task_name: str) -> bool:
        """移除任务配置"""
        config = self.get_config()
        
        config.tasks = [task for task in config.tasks if task.name != task_name]
        return self.save_config(config)
    
    def get_task_config(self, task_name: str) -> Optional[TaskConfig]:
        """获取任务配置"""
        config = self.get_config()
        
        for task in config.tasks:
            if task.name == task_name:
                return task
        return None
    
    def reset_to_default(self) -> bool:
        """重置为默认配置"""
        return self.save_config(self.default_config)
    
    def backup_config(self, backup_name: str = None) -> bool:
        """备份配置"""
        if backup_name is None:
            from datetime import datetime
            backup_name = datetime.now().strftime("backup_%Y%m%d_%H%M%S.json")
        
        backup_file = self.config_dir / backup_name
        
        try:
            if self.config_file.exists():
                import shutil
                shutil.copy2(self.config_file, backup_file)
                self.logger.info(f"配置备份完成: {backup_file}")
                return True
        except Exception as e:
            self.logger.error(f"配置备份失败: {e}")
        
        return False
    
    def restore_config(self, backup_name: str) -> bool:
        """恢复配置"""
        backup_file = self.config_dir / backup_name
        
        if not backup_file.exists():
            self.logger.error(f"备份文件不存在: {backup_file}")
            return False
        
        try:
            with open(backup_file, 'r', encoding='utf-8') as f:
                config_data = json.load(f)
            
            config = AutomationConfig(**config_data)
            return self.save_config(config)
            
        except Exception as e:
            self.logger.error(f"恢复配置失败: {e}")
            return False
    
    def list_backups(self) -> List[str]:
        """列出所有备份文件"""
        backups = []
        try:
            for file in self.config_dir.glob("backup_*.json"):
                backups.append(file.name)
        except Exception as e:
            self.logger.error(f"列出备份文件失败: {e}")
        
        return sorted(backups, reverse=True)
    
    def validate_config(self, config: AutomationConfig) -> List[str]:
        """验证配置"""
        errors = []
        
        # 验证窗口配置
        if not config.window.title:
            errors.append("窗口标题不能为空")
        
        if config.window.check_interval <= 0:
            errors.append("窗口检查间隔必须大于0")
        
        # 验证任务配置
        task_names = set()
        for task in config.tasks:
            if not task.name:
                errors.append("任务名称不能为空")
            elif task.name in task_names:
                errors.append(f"任务名称重复: {task.name}")
            else:
                task_names.add(task.name)
            
            if task.timeout <= 0:
                errors.append(f"任务 {task.name} 的超时时间必须大于0")
        
        # 验证模板目录
        if not config.template_dir:
            errors.append("模板目录不能为空")
        
        # 验证执行间隔
        if config.execution_interval < 0:
            errors.append("执行间隔不能为负数")
        
        return errors
    
    def export_config(self, export_path: str) -> bool:
        """导出配置到指定路径"""
        try:
            config = self.get_config()
            export_file = Path(export_path)
            export_file.parent.mkdir(parents=True, exist_ok=True)
            
            config_data = asdict(config)
            with open(export_file, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)
            
            self.logger.info(f"配置导出完成: {export_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"导出配置失败: {e}")
            return False
    
    def import_config(self, import_path: str) -> bool:
        """从指定路径导入配置"""
        try:
            import_file = Path(import_path)
            if not import_file.exists():
                self.logger.error(f"导入文件不存在: {import_file}")
                return False
            
            with open(import_file, 'r', encoding='utf-8') as f:
                config_data = json.load(f)
            
            config = AutomationConfig(**config_data)
            
            # 验证配置
            errors = self.validate_config(config)
            if errors:
                self.logger.error(f"导入的配置无效: {'; '.join(errors)}")
                return False
            
            return self.save_config(config)
            
        except Exception as e:
            self.logger.error(f"导入配置失败: {e}")
            return False