#!/usr/bin/env python3
"""
游戏自动化工具主启动文件
提供GUI界面来管理和运行自动化任务
"""

import sys
import os
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

try:
    from gui.main_window import main
    
    if __name__ == "__main__":
        print("启动游戏自动化工具...")
        print("项目目录:", project_root)
        
        # 确保必要的目录存在
        directories = ["config", "templates", "logs", "screenshots"]
        for directory in directories:
            (project_root / directory).mkdir(exist_ok=True)
            print(f"✓ 确保目录存在: {directory}/")
        
        # 初始化配置管理器（会自动创建默认配置文件）
        try:
            from core.config_manager import ConfigManager
            config_manager = ConfigManager()
            config = config_manager.load_config()
            print(f"✓ 配置加载成功")
            print(f"  - 窗口标题: {config.window.title}")
            print(f"  - 任务数量: {len(config.tasks)}")
            enabled_count = sum(1 for task in config.tasks if task.enabled)
            print(f"  - 启用任务: {enabled_count}/{len(config.tasks)}")
        except Exception as e:
            print(f"⚠ 配置初始化警告: {e}")
            print("  程序将使用默认配置继续运行")
        
        # 启动GUI
        main()
        
except ImportError as e:
    print(f"导入模块失败: {e}")
    print("请确保已安装所有依赖项")
    print("可以尝试运行: pip install -r requirements.txt")
    sys.exit(1)
    
except Exception as e:
    print(f"启动失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)