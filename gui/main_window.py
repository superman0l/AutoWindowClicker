"""
GUI主界面模块
提供用户友好的图形界面来管理自动化任务
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import threading
import time
from typing import Dict, Any, Optional
from datetime import datetime
import os

from core.app_controller import get_app_instance
from core.task_system import TaskStatus
from core.automation_tool import InputMethod, ScreencapMethod


class AutomationGUI:
    """自动化程序GUI主界面"""
    
    def __init__(self):
        self.root = tk.Tk()
        self.app_controller = get_app_instance()
        
        # 状态变量
        self.is_refreshing = False
        self.update_thread: Optional[threading.Thread] = None
        self.should_stop_update = False
        
        # 设置窗口
        self._setup_window()
        
        # 创建界面
        self._create_widgets()
        
        # 绑定事件
        self._bind_events()
        
        # 初始化界面
        self._refresh_all()
        
        # 注册状态回调
        self.app_controller.add_status_callback(self._on_status_change)
    
    def _setup_window(self):
        """设置主窗口"""
        self.root.title("游戏自动化工具")
        self.root.geometry("1000x700")
        self.root.minsize(800, 600)
        
        # 设置窗口图标（如果有的话）
        try:
            self.root.iconbitmap("assets/icon.ico")
        except:
            pass
        
        # 窗口关闭事件
        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)
    
    def _create_widgets(self):
        """创建界面组件"""
        # 创建主框架
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 配置网格权重
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(2, weight=1)
        
        # 顶部控制面板
        self._create_control_panel(main_frame)
        
        # 状态信息面板
        self._create_status_panel(main_frame)
        
        # 任务管理面板
        self._create_task_panel(main_frame)
        
        # 底部日志面板
        self._create_log_panel(main_frame)
    
    def _create_control_panel(self, parent):
        """创建控制面板"""
        control_frame = ttk.LabelFrame(parent, text="控制面板", padding="5")
        control_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 5))
        
        # 主控制按钮
        self.start_button = ttk.Button(control_frame, text="启动", command=self._start_automation)
        self.start_button.grid(row=0, column=0, padx=(0, 5))
        
        self.stop_button = ttk.Button(control_frame, text="停止", command=self._stop_automation, state="disabled")
        self.stop_button.grid(row=0, column=1, padx=5)
        
        self.pause_button = ttk.Button(control_frame, text="暂停", command=self._pause_automation, state="disabled")
        self.pause_button.grid(row=0, column=2, padx=5)
        
        # 分隔线
        ttk.Separator(control_frame, orient="vertical").grid(row=0, column=3, sticky=(tk.N, tk.S), padx=10)
        
        # 配置按钮
        ttk.Button(control_frame, text="重新加载配置", command=self._reload_config).grid(row=0, column=4, padx=5)
        ttk.Button(control_frame, text="截图", command=self._take_screenshot).grid(row=0, column=5, padx=5)

        # 调试开关（识别成功后输出位置截图）
        self.debug_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(control_frame, text="识别调试(保存定位截图)", variable=self.debug_var, command=self._toggle_debug).grid(row=0, column=6, padx=(20, 5))

        # 窗口标题设置
        ttk.Label(control_frame, text="窗口标题:").grid(row=0, column=7, padx=(20, 5))
        self.window_title_var = tk.StringVar()
        window_title_entry = ttk.Entry(control_frame, textvariable=self.window_title_var, width=15)
        window_title_entry.grid(row=0, column=8, padx=5)
        ttk.Button(control_frame, text="更新", command=self._update_window_title).grid(row=0, column=9, padx=5)

        # 系统设置（内嵌于控制面板第二行）
        methods = [
            "pydirectinput",
            "pyautogui",
            "win32_message",
            "win32_seize",
        ]  # 已隐藏 touch_injection 入口
        touch_modes = [
            "synthetic_touch",
            "synthetic_mouse",
            "legacy_touch",
        ]
        capturers = [
            "mss",
            "pyautogui",
            "win32_gdi",
        ]

        tool = self.app_controller.automation_tool
        current_method = tool.input_method.value if tool else "pydirectinput"
        current_touch = (tool.input_options or {}).get("touch_mode", "synthetic_touch") if tool else "synthetic_touch"
        current_cap = tool.screencap_method.value if tool else "mss"

        ttk.Separator(control_frame, orient="horizontal").grid(row=1, column=0, columnspan=10, sticky=(tk.E, tk.W), pady=(8, 4))

        ttk.Label(control_frame, text="输入:").grid(row=2, column=0, padx=(0, 5))
        self.input_method_var = tk.StringVar(value=current_method)
        self.input_method_combo = ttk.Combobox(control_frame, textvariable=self.input_method_var, values=methods, state="readonly", width=15)
        self.input_method_combo.grid(row=2, column=1, padx=5)
        self.input_method_combo.bind("<<ComboboxSelected>>", self._on_input_method_change)

        # 隐藏触摸模式相关控件
        self.touch_mode_label = ttk.Label(control_frame, text="模式:")
        self.touch_mode_label.grid(row=2, column=2, padx=(10, 5))
        self.touch_mode_var = tk.StringVar(value=current_touch)
        self.touch_mode_combo = ttk.Combobox(control_frame, textvariable=self.touch_mode_var, values=touch_modes, state="disabled", width=15)
        self.touch_mode_combo.grid(row=2, column=3, padx=5)
        # 从界面移除
        self.touch_mode_label.grid_remove()
        self.touch_mode_combo.grid_remove()

        ttk.Label(control_frame, text="截图:").grid(row=2, column=4, padx=(10, 5))
        self.screencap_method_var = tk.StringVar(value=current_cap)
        self.screencap_combo = ttk.Combobox(control_frame, textvariable=self.screencap_method_var, values=capturers, state="readonly", width=12)
        self.screencap_combo.grid(row=2, column=5, padx=5)

        ttk.Button(control_frame, text="应用设置", command=self._apply_system_settings).grid(row=2, column=6, padx=(10, 5))

        # 根据方法启用/禁用触摸模式
        self._on_input_method_change()
        
    def _apply_system_settings(self):
        """应用 GUI 中选择的系统级设置（仅内存生效）"""
        try:
            method_str = (self.input_method_var.get() or "").strip().lower()
            touch_mode = (self.touch_mode_var.get() or "").strip().lower()
            cap_str = (self.screencap_method_var.get() or "").strip().lower()

            method_map = {
                "pydirectinput": InputMethod.PYDIRECTINPUT,
                "pyautogui": InputMethod.PYAUTOGUI,
                "win32_message": InputMethod.WIN32_MESSAGE,
                "win32_seize": InputMethod.WIN32_SEIZE,
            }
            cap_map = {
                "mss": ScreencapMethod.MSS,
                "pyautogui": ScreencapMethod.PYAUTOGUI,
                "win32_gdi": ScreencapMethod.WIN32_GDI,
            }

            method = method_map.get(method_str, InputMethod.PYDIRECTINPUT)
            cap = cap_map.get(cap_str, ScreencapMethod.MSS)

            options = {}
            # 已隐藏 TOUCH_INJECTION，不再提供 touch_mode 选项

            tool = self.app_controller.automation_tool
            if tool:
                tool.set_input_method(method, options)
                tool.set_screencap_method(cap)

            messagebox.showinfo("信息", "系统设置已应用")
        except Exception as e:
            messagebox.showerror("错误", f"应用系统设置失败: {e}")

    def _on_input_method_change(self, event=None):
        """输入方法切换时，保持触摸模式控件隐藏/禁用"""
        try:
            # 永远禁用并隐藏
            self.touch_mode_combo.config(state="disabled")
            try:
                self.touch_mode_label.grid_remove()
            except Exception:
                pass
            try:
                self.touch_mode_combo.grid_remove()
            except Exception:
                pass
        except Exception:
            pass

    def _refresh_system_settings(self):
        """刷新系统设置控件的当前值"""
        try:
            tool = self.app_controller.automation_tool
            if not tool:
                return
            self.input_method_var.set(getattr(tool.input_method, "value", "pydirectinput"))
            self.screencap_method_var.set(getattr(tool.screencap_method, "value", "mss"))
            touch_mode = "synthetic_touch"
            try:
                touch_mode = (tool.input_options or {}).get("touch_mode", touch_mode)
            except Exception:
                pass
            self.touch_mode_var.set(touch_mode)
            self._on_input_method_change()
        except Exception as e:
            print(f"刷新系统设置异常: {e}")

    def _create_status_panel(self, parent):
        """创建状态面板"""
        status_frame = ttk.LabelFrame(parent, text="状态信息", padding="5")
        status_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        status_frame.columnconfigure(1, weight=1)
        
        # 状态标签
        self.status_labels = {}
        
        labels = [
            ("运行状态:", "status"),
            ("当前周期:", "cycle"),
            ("下次执行:", "next_execution"),
            ("窗口状态:", "window"),
            ("启用任务:", "enabled_tasks")
        ]
        
        for i, (text, key) in enumerate(labels):
            ttk.Label(status_frame, text=text).grid(row=0, column=i*2, sticky=tk.W, padx=(0, 5))
            label = ttk.Label(status_frame, text="未知", foreground="gray")
            label.grid(row=0, column=i*2+1, sticky=tk.W, padx=(0, 20))
            self.status_labels[key] = label
    
    def _create_task_panel(self, parent):
        """创建任务管理面板"""
        task_frame = ttk.LabelFrame(parent, text="任务管理", padding="5")
        task_frame.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        task_frame.columnconfigure(0, weight=1)
        task_frame.rowconfigure(0, weight=1)
        
        # 任务列表
        self._create_task_tree(task_frame)
        
        # 任务操作按钮
        self._create_task_buttons(task_frame)
    
    def _create_task_tree(self, parent):
        """创建任务树形列表"""
        # 创建Treeview
        columns = ("type", "description", "enabled", "status", "last_result", "execution_time")
        self.task_tree = ttk.Treeview(parent, columns=columns, show="tree headings", height=10)
        
        # 设置列标题
        self.task_tree.heading("#0", text="任务名称")
        self.task_tree.heading("type", text="类型")
        self.task_tree.heading("description", text="描述")
        self.task_tree.heading("enabled", text="启用")
        self.task_tree.heading("status", text="状态")
        self.task_tree.heading("last_result", text="上次结果")
        self.task_tree.heading("execution_time", text="执行时间(s)")
        
        # 设置列宽
        self.task_tree.column("#0", width=150, minwidth=100)
        self.task_tree.column("type", width=100, minwidth=80)
        self.task_tree.column("description", width=200, minwidth=150)
        self.task_tree.column("enabled", width=60, minwidth=50)
        self.task_tree.column("status", width=80, minwidth=60)
        self.task_tree.column("last_result", width=100, minwidth=80)
        self.task_tree.column("execution_time", width=100, minwidth=80)
        
        self.task_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 滚动条
        task_scrollbar = ttk.Scrollbar(parent, orient="vertical", command=self.task_tree.yview)
        task_scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.task_tree.configure(yscrollcommand=task_scrollbar.set)
        
        # 绑定双击事件
        self.task_tree.bind("<Double-1>", self._on_task_double_click)
        self.task_tree.bind("<Button-3>", self._on_task_right_click)  # 右键菜单
    
    def _create_task_buttons(self, parent):
        """创建任务操作按钮"""
        button_frame = ttk.Frame(parent)
        button_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(5, 0))
        
        ttk.Button(button_frame, text="执行选中任务", command=self._execute_selected_task).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(button_frame, text="启用/禁用", command=self._toggle_task_enabled).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="刷新", command=self._refresh_tasks).pack(side=tk.RIGHT)
    
    def _create_log_panel(self, parent):
        """创建日志面板"""
        log_frame = ttk.LabelFrame(parent, text="执行历史", padding="5")
        log_frame.grid(row=3, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(5, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        
        # 日志列表
        columns = ("task", "status", "message", "time", "timestamp")
        self.log_tree = ttk.Treeview(log_frame, columns=columns, show="headings", height=6)
        
        self.log_tree.heading("task", text="任务")
        self.log_tree.heading("status", text="状态")
        self.log_tree.heading("message", text="消息")
        self.log_tree.heading("time", text="耗时")
        self.log_tree.heading("timestamp", text="时间")
        
        self.log_tree.column("task", width=150)
        self.log_tree.column("status", width=80)
        self.log_tree.column("message", width=300)
        self.log_tree.column("time", width=80)
        self.log_tree.column("timestamp", width=150)
        
        self.log_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 日志滚动条
        log_scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_tree.yview)
        log_scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.log_tree.configure(yscrollcommand=log_scrollbar.set)
        
        # 日志操作按钮
        log_button_frame = ttk.Frame(log_frame)
        log_button_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(5, 0))
        
        ttk.Button(log_button_frame, text="清空历史", command=self._clear_history).pack(side=tk.LEFT)
        ttk.Button(log_button_frame, text="刷新历史", command=self._refresh_history).pack(side=tk.RIGHT)
    
    def _bind_events(self):
        """绑定事件"""
        # 开启自动更新线程
        self._start_auto_update()
    
    def _start_auto_update(self):
        """开启自动更新线程"""
        if self.update_thread and self.update_thread.is_alive():
            return
        
        self.should_stop_update = False
        self.update_thread = threading.Thread(target=self._auto_update_loop, daemon=True)
        self.update_thread.start()
    
    def _auto_update_loop(self):
        """自动更新循环"""
        while not self.should_stop_update:
            try:
                # 在主线程中更新GUI
                self.root.after(0, self._refresh_status)
                time.sleep(2)  # 每2秒更新一次
            except Exception as e:
                print(f"自动更新异常: {e}")
                time.sleep(5)
    
    def _on_status_change(self, status: Dict[str, Any]):
        """状态变化回调"""
        # 在主线程中更新GUI
        self.root.after(0, lambda: self._update_status_display(status))
    
    def _update_status_display(self, status: Dict[str, Any]):
        """更新状态显示"""
        try:
            # 更新状态标签
            is_running = status.get("is_running", False)
            is_paused = status.get("is_paused", False)
            
            # 运行状态
            if is_running:
                if is_paused:
                    status_text = "已暂停"
                    status_color = "orange"
                else:
                    status_text = "运行中"
                    status_color = "green"
            else:
                status_text = "已停止"
                status_color = "red"
            
            self.status_labels["status"].config(text=status_text, foreground=status_color)
            
            # 当前周期
            cycle = status.get("current_cycle", 0)
            self.status_labels["cycle"].config(text=f"#{cycle}", foreground="black")
            
            # 下次执行时间
            next_time = status.get("next_execution_time", 0)
            if next_time > 0:
                next_str = datetime.fromtimestamp(next_time).strftime("%H:%M:%S")
                remaining = max(0, next_time - time.time())
                next_text = f"{next_str} ({remaining:.0f}s)"
            else:
                next_text = "未安排"
            self.status_labels["next_execution"].config(text=next_text, foreground="black")
            
            # 窗口状态
            window_available = status.get("window_available", False)
            window_text = "可用" if window_available else "不可用"
            window_color = "green" if window_available else "red"
            self.status_labels["window"].config(text=window_text, foreground=window_color)
            
            # 启用任务数
            task_summary = status.get("tasks", {})
            enabled_count = task_summary.get("enabled_tasks", 0)
            total_count = task_summary.get("total_tasks", 0)
            self.status_labels["enabled_tasks"].config(text=f"{enabled_count}/{total_count}", foreground="black")
            
            # 更新按钮状态
            self._update_button_states(is_running, is_paused)

            # 同步调试开关显示
            self.debug_var.set(bool(status.get("debug_enabled", False)))
            
        except Exception as e:
            print(f"更新状态显示异常: {e}")
    
    def _update_button_states(self, is_running: bool, is_paused: bool):
        """更新按钮状态"""
        if is_running:
            self.start_button.config(state="disabled")
            self.stop_button.config(state="normal")
            if is_paused:
                self.pause_button.config(text="恢复", state="normal")
            else:
                self.pause_button.config(text="暂停", state="normal")
        else:
            self.start_button.config(state="normal")
            self.stop_button.config(state="disabled")
            self.pause_button.config(state="disabled")
    
    def _refresh_all(self):
        """刷新所有数据"""
        self._refresh_status()
        self._refresh_tasks()
        self._refresh_history()
        self._refresh_window_title()
        self._refresh_system_settings()
    
    def _refresh_status(self):
        """刷新状态信息"""
        if self.is_refreshing:
            return
        
        try:
            status = self.app_controller.get_status()
            self._update_status_display(status)
        except Exception as e:
            print(f"刷新状态异常: {e}")
    
    def _refresh_tasks(self):
        """刷新任务列表"""
        try:
            # 清空现有项目
            for item in self.task_tree.get_children():
                self.task_tree.delete(item)
            
            # 获取任务列表
            tasks = self.app_controller.get_task_list()
            
            for task in tasks:
                # 状态颜色
                status = task.get("status", "pending")
                if status == "success":
                    status_color = "green"
                elif status == "failed":
                    status_color = "red"
                elif status == "running":
                    status_color = "blue"
                else:
                    status_color = "gray"
                
                # 启用状态
                enabled_text = "是" if task.get("enabled", False) else "否"
                enabled_color = "green" if task.get("enabled", False) else "red"
                
                # 执行结果
                last_result = task.get("last_result")
                if last_result:
                    result_text = last_result.get("status", "未知")
                    exec_time = f"{last_result.get('execution_time', 0):.2f}"
                else:
                    result_text = "未执行"
                    exec_time = "-"
                
                # 插入任务项
                item = self.task_tree.insert("", "end", 
                    text=task.get("name", "未知任务"),
                    values=(
                        task.get("type", "unknown"),
                        task.get("description", ""),
                        enabled_text,
                        status,
                        result_text,
                        exec_time
                    )
                )
                
                # 设置颜色标签
                self.task_tree.set(item, "enabled", enabled_text)
                
        except Exception as e:
            messagebox.showerror("错误", f"刷新任务列表失败: {e}")
    
    def _refresh_history(self):
        """刷新执行历史"""
        try:
            # 清空现有项目
            for item in self.log_tree.get_children():
                self.log_tree.delete(item)
            
            # 获取执行历史
            history = self.app_controller.get_execution_history(50)
            
            for entry in reversed(history):  # 最新的在上面
                status = entry.get("status", "unknown")
                status_color = {
                    "success": "green",
                    "failed": "red",
                    "timeout": "orange",
                    "cancelled": "gray"
                }.get(status, "black")
                
                item = self.log_tree.insert("", "end", values=(
                    entry.get("task_name", ""),
                    status,
                    entry.get("message", ""),
                    f"{entry.get('execution_time', 0):.2f}",
                    entry.get("timestamp", "")
                ))
                
        except Exception as e:
            messagebox.showerror("错误", f"刷新执行历史失败: {e}")
    
    def _refresh_window_title(self):
        """刷新窗口标题"""
        try:
            config = self.app_controller.config_manager.get_config()
            self.window_title_var.set(config.window.title)
            # 同步调试开关
            status = self.app_controller.get_status()
            self.debug_var.set(bool(status.get("debug_enabled", False)))
        except Exception as e:
            print(f"刷新窗口标题失败: {e}")
    
    # 事件处理方法
    def _start_automation(self):
        """启动自动化"""
        try:
            self.app_controller.start()
            messagebox.showinfo("信息", "自动化程序已启动")
        except Exception as e:
            messagebox.showerror("错误", f"启动失败: {e}")
    
    def _stop_automation(self):
        """停止自动化"""
        try:
            self.app_controller.stop()
            messagebox.showinfo("信息", "自动化程序已停止")
        except Exception as e:
            messagebox.showerror("错误", f"停止失败: {e}")
    
    def _pause_automation(self):
        """暂停/恢复自动化"""
        try:
            status = self.app_controller.get_status()
            if status.get("is_paused", False):
                self.app_controller.resume()
                messagebox.showinfo("信息", "自动化程序已恢复")
            else:
                self.app_controller.pause()
                messagebox.showinfo("信息", "自动化程序已暂停")
        except Exception as e:
            messagebox.showerror("错误", f"暂停/恢复失败: {e}")
    
    def _reload_config(self):
        """重新加载配置"""
        try:
            if self.app_controller.reload_config():
                self._refresh_all()
                messagebox.showinfo("信息", "配置已重新加载")
            else:
                messagebox.showerror("错误", "配置重新加载失败")
        except Exception as e:
            messagebox.showerror("错误", f"重新加载配置失败: {e}")
    
    def _take_screenshot(self):
        """截图"""
        try:
            if self.app_controller.take_screenshot():
                messagebox.showinfo("信息", "截图已保存到screenshots目录")
            else:
                messagebox.showerror("错误", "截图失败")
        except Exception as e:
            messagebox.showerror("错误", f"截图失败: {e}")
    
    def _update_window_title(self):
        """更新窗口标题"""
        try:
            new_title = self.window_title_var.get().strip()
            if new_title:
                if self.app_controller.update_window_title(new_title):
                    messagebox.showinfo("信息", f"窗口标题已更新为: {new_title}")
                else:
                    messagebox.showerror("错误", "更新窗口标题失败")
            else:
                messagebox.showwarning("警告", "窗口标题不能为空")
        except Exception as e:
            messagebox.showerror("错误", f"更新窗口标题失败: {e}")
    
    def _execute_selected_task(self):
        """执行选中的任务"""
        selected = self.task_tree.selection()
        if not selected:
            messagebox.showwarning("警告", "请先选择一个任务")
            return
        
        try:
            task_name = self.task_tree.item(selected[0])["text"]
            
            # 在新线程中执行，避免阻塞GUI
            def execute_task():
                result = self.app_controller.execute_task(task_name)
                if result:
                    message = f"任务 '{task_name}' 执行完成\n状态: {result.status.value}\n消息: {result.message}"
                    self.root.after(0, lambda: messagebox.showinfo("任务执行结果", message))
                    self.root.after(0, self._refresh_tasks)
                    self.root.after(0, self._refresh_history)
            
            threading.Thread(target=execute_task, daemon=True).start()
            messagebox.showinfo("信息", f"任务 '{task_name}' 开始执行...")
            
        except Exception as e:
            messagebox.showerror("错误", f"执行任务失败: {e}")
    
    def _toggle_task_enabled(self):
        """切换任务启用状态"""
        selected = self.task_tree.selection()
        if not selected:
            messagebox.showwarning("警告", "请先选择一个任务")
            return
        
        try:
            task_name = self.task_tree.item(selected[0])["text"]
            current_values = self.task_tree.item(selected[0])["values"]
            current_enabled = current_values[2] == "是"  # enabled列
            
            new_enabled = not current_enabled
            if self.app_controller.enable_task(task_name, new_enabled):
                status = "启用" if new_enabled else "禁用"
                messagebox.showinfo("信息", f"任务 '{task_name}' 已{status}")
                self._refresh_tasks()
            else:
                messagebox.showerror("错误", "更新任务状态失败")
                
        except Exception as e:
            messagebox.showerror("错误", f"切换任务状态失败: {e}")
    
    
    def _clear_history(self):
        """清空执行历史"""
        if messagebox.askyesno("确认清空", "确定要清空执行历史吗？"):
            try:
                self.app_controller.task_manager.execution_history.clear()
                self._refresh_history()
                messagebox.showinfo("信息", "执行历史已清空")
            except Exception as e:
                messagebox.showerror("错误", f"清空历史失败: {e}")
    
    def _on_task_double_click(self, event):
        """任务双击事件"""
        self._execute_selected_task()
    
    def _on_task_right_click(self, event):
        """任务右键菜单"""
        # 创建右键菜单
        context_menu = tk.Menu(self.root, tearoff=0)
        context_menu.add_command(label="执行任务", command=self._execute_selected_task)
        context_menu.add_command(label="启用/禁用", command=self._toggle_task_enabled)
        
        try:
            context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            context_menu.grab_release()

    def _toggle_debug(self):
        """切换识别调试开关"""
        try:
            enabled = bool(self.debug_var.get())
            self.app_controller.set_debug_enabled(enabled)
            messagebox.showinfo("信息", f"识别调试已{'开启' if enabled else '关闭'}。\n开启后，在识别并点击成功时会保存标注截图到 screenshots/debug/")
        except Exception as e:
            messagebox.showerror("错误", f"切换调试开关失败: {e}")
    
    def _on_closing(self):
        """窗口关闭事件"""
        if messagebox.askyesno("确认退出", "确定要退出自动化工具吗？"):
            # 停止自动更新线程
            self.should_stop_update = True
            
            # 停止自动化程序
            try:
                self.app_controller.stop()
            except:
                pass
            
            # 清理资源
            try:
                self.app_controller.cleanup()
            except:
                pass
            
            self.root.destroy()
    
    def run(self):
        """运行GUI"""
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            self._on_closing()


def main():
    """主函数"""
    try:
        app = AutomationGUI()
        app.run()
    except Exception as e:
        print(f"GUI启动失败: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()