#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
URL内容审核GUI工具
支持上传txt文件，逐条审核视频/图片URL，并导出审核结果
"""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pandas as pd
from datetime import datetime
import os
import requests
from PIL import Image, ImageTk
import io
from typing import List, Dict, Optional
import threading
import cv2
import numpy as np
import tempfile
import json
import hashlib

# 禁用SSL警告
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class URLReviewerGUI:
    """URL审核GUI应用"""
    
    def __init__(self, root):
        self.root = root
        self.root.title("URL内容审核工具")
        # 使用更合理的窗口大小，适应常见屏幕
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        # 窗口大小设为屏幕的85%，确保不会超出
        window_width = int(screen_width * 0.85)
        window_height = int(screen_height * 0.85)
        self.root.geometry(f"{window_width}x{window_height}")
        self.root.minsize(1000, 700)
        
        # 数据存储
        self.urls: List[str] = []
        self.current_index: int = -1
        self.results: List[Dict[str, str]] = []  # [{'url': '...', 'status': '...', 'note': '...'}]
        
        # 当前文件路径和对应的审核结果文件路径
        self.current_file_path: Optional[str] = None
        self.results_file_path: Optional[str] = None
        
        # 当前显示的媒体类型
        self.current_media_type: Optional[str] = None
        
        # 视频播放相关
        self.video_cap = None
        self.video_playing = False
        self.video_thread = None
        self.temp_video_file = None
        self.video_total_frames = 0
        self.video_current_frame = 0
        self.video_fps = 25
        self.video_duration = 0.0
        self.volume = 50  # 音量（0-100），仅UI显示，实际音量控制需要其他库
        self.progress_dragging = False  # 进度条是否正在拖拽
        self.controls_hide_timer = None  # 控制栏隐藏定时器
        self.controls_visible = False  # 控制栏是否可见
        
        # 创建界面
        self.create_widgets()
        
        # 绑定键盘事件
        self.bind_keyboard_events()
        
    def create_widgets(self):
        """创建界面组件"""
        # 顶部：文件上传区域（减少留白）
        upload_frame = tk.Frame(self.root, pady=5)
        upload_frame.pack(fill=tk.X, padx=10)
        
        tk.Button(
            upload_frame,
            text="上传TXT文件",
            command=self.upload_file,
            font=("Arial", 12),
            bg="#4CAF50",
            fg="white",
            padx=20,
            pady=5
        ).pack(side=tk.LEFT)
        
        self.file_label = tk.Label(
            upload_frame,
            text="未选择文件",
            font=("Arial", 10),
            fg="gray"
        )
        self.file_label.pack(side=tk.LEFT, padx=10)
        
        # 进度显示
        self.progress_label = tk.Label(
            upload_frame,
            text="",
            font=("Arial", 10),
            fg="blue"
        )
        self.progress_label.pack(side=tk.LEFT, padx=10)
        
        # 分隔线（减少留白）
        tk.Frame(self.root, height=1, bg="gray").pack(fill=tk.X, padx=10, pady=2)
        
        # 中间：左右分栏布局（减少留白）
        content_frame = tk.Frame(self.root)
        content_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=2)
        
        # 左侧：URL列表区域和按钮区域（使用可滚动区域）
        left_frame = tk.Frame(content_frame, width=280, relief=tk.SUNKEN, bd=2)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, padx=(0, 3))
        left_frame.pack_propagate(False)  # 保持固定宽度
        
        # URL列表标题
        tk.Label(
            left_frame,
            text="URL列表",
            font=("Arial", 11, "bold"),
            bg="#e0e0e0",
            pady=3
        ).pack(fill=tk.X)
        
        # URL列表（使用Listbox，限制高度）
        listbox_frame = tk.Frame(left_frame)
        listbox_frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        
        scrollbar = tk.Scrollbar(listbox_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.url_listbox = tk.Listbox(
            listbox_frame,
            yscrollcommand=scrollbar.set,
            font=("Arial", 8),
            selectmode=tk.SINGLE
        )
        self.url_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.url_listbox.yview)
        
        # 绑定列表点击事件
        self.url_listbox.bind('<<ListboxSelect>>', self.on_listbox_select)
        
        # === 左侧下方：所有操作按钮区域（固定高度，可滚动）===
        # 创建固定高度的按钮容器，避免超出屏幕
        buttons_canvas_frame = tk.Frame(left_frame)
        buttons_canvas_frame.pack(fill=tk.BOTH, expand=False, padx=2, pady=2)
        # 限制最大高度为350像素，确保不超出屏幕
        buttons_canvas_frame.config(height=350)
        buttons_canvas_frame.pack_propagate(False)
        
        buttons_scrollbar = tk.Scrollbar(buttons_canvas_frame, orient=tk.VERTICAL)
        buttons_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        buttons_canvas = tk.Canvas(
            buttons_canvas_frame,
            yscrollcommand=buttons_scrollbar.set,
            bg="#f0f0f0",
            highlightthickness=0,
            height=350
        )
        buttons_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        buttons_scrollbar.config(command=buttons_canvas.yview)
        
        # 在Canvas中创建按钮框架
        left_buttons_frame = tk.Frame(buttons_canvas, bg="#f0f0f0")
        buttons_canvas_window = buttons_canvas.create_window(0, 0, anchor=tk.NW, window=left_buttons_frame)
        
        # 更新滚动区域
        def configure_scroll_region(event=None):
            buttons_canvas.configure(scrollregion=buttons_canvas.bbox("all"))
            # 确保按钮框架宽度与Canvas一致
            canvas_width = buttons_canvas.winfo_width()
            if canvas_width > 1:
                buttons_canvas.itemconfig(buttons_canvas_window, width=canvas_width)
        
        buttons_canvas.bind('<Configure>', lambda e: configure_scroll_region())
        left_buttons_frame.bind('<Configure>', lambda e: configure_scroll_region())
        
        # 鼠标滚轮支持（只在Canvas区域有效）
        def on_mousewheel(event):
            # 检查鼠标是否在Canvas区域内
            x, y = buttons_canvas.winfo_pointerx(), buttons_canvas.winfo_pointery()
            widget_x = buttons_canvas.winfo_rootx()
            widget_y = buttons_canvas.winfo_rooty()
            widget_width = buttons_canvas.winfo_width()
            widget_height = buttons_canvas.winfo_height()
            if (widget_x <= x <= widget_x + widget_width and 
                widget_y <= y <= widget_y + widget_height):
                buttons_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        
        buttons_canvas.bind("<MouseWheel>", on_mousewheel)
        left_buttons_frame.bind("<MouseWheel>", on_mousewheel)
        
        # 三个审核按钮（垂直排列，减小尺寸和间距）
        self.unavailable_btn = tk.Button(
            left_buttons_frame,
            text="不可用 (←)",
            command=lambda: self.mark_status("不可用"),
            font=("Arial", 10, "bold"),
            bg="#f44336",
            fg="white",
            width=22,
            height=1,
            cursor="hand2"
        )
        self.unavailable_btn.pack(fill=tk.X, padx=2, pady=1)
        
        self.clip_available_btn = tk.Button(
            left_buttons_frame,
            text="剪辑可用 (回车)",
            command=lambda: self.mark_status("剪辑可用"),
            font=("Arial", 10, "bold"),
            bg="#FF9800",
            fg="white",
            width=22,
            height=1,
            cursor="hand2"
        )
        self.clip_available_btn.pack(fill=tk.X, padx=2, pady=1)
        
        self.available_btn = tk.Button(
            left_buttons_frame,
            text="可用 (→)",
            command=lambda: self.mark_status("可用"),
            font=("Arial", 10, "bold"),
            bg="#4CAF50",
            fg="white",
            width=22,
            height=1,
            cursor="hand2"
        )
        self.available_btn.pack(fill=tk.X, padx=2, pady=1)
        
        # 分隔线
        tk.Frame(left_buttons_frame, height=1, bg="gray").pack(fill=tk.X, padx=3, pady=2)
        
        # 备注输入框
        tk.Label(
            left_buttons_frame,
            text="备注:",
            font=("Arial", 8, "bold")
        ).pack(anchor=tk.W, padx=2, pady=(1, 0))
        
        self.note_entry = tk.Entry(
            left_buttons_frame,
            font=("Arial", 8),
            width=25
        )
        self.note_entry.pack(fill=tk.X, padx=2, pady=1)
        
        # 绑定回车键快速提交
        self.note_entry.bind("<Return>", lambda e: self.available_btn.focus_set())
        
        # 分隔线
        tk.Frame(left_buttons_frame, height=1, bg="gray").pack(fill=tk.X, padx=3, pady=2)
        
        # 导航按钮（水平排列）
        nav_frame = tk.Frame(left_buttons_frame)
        nav_frame.pack(fill=tk.X, padx=2, pady=1)
        
        self.prev_btn = tk.Button(
            nav_frame,
            text="上一个 (↑)",
            command=self.prev_item,
            font=("Arial", 8),
            width=9
        )
        self.prev_btn.pack(side=tk.LEFT, padx=1, fill=tk.X, expand=True)
        
        self.next_btn = tk.Button(
            nav_frame,
            text="下一个 (↓)",
            command=self.next_item,
            font=("Arial", 8),
            width=9
        )
        self.next_btn.pack(side=tk.LEFT, padx=1, fill=tk.X, expand=True)
        
        # 分隔线
        tk.Frame(left_buttons_frame, height=1, bg="gray").pack(fill=tk.X, padx=3, pady=2)
        
        # 提交、导出和清空按钮（垂直排列，减小尺寸）
        self.submit_btn = tk.Button(
            left_buttons_frame,
            text="提交审核结果",
            command=self.submit_results,
            font=("Arial", 9, "bold"),
            bg="#2196F3",
            fg="white",
            width=22
        )
        self.submit_btn.pack(fill=tk.X, padx=2, pady=1)
        
        self.export_btn = tk.Button(
            left_buttons_frame,
            text="导出结果",
            command=self.export_results,
            font=("Arial", 9, "bold"),
            bg="#9C27B0",
            fg="white",
            width=22
        )
        self.export_btn.pack(fill=tk.X, padx=2, pady=1)
        
        self.clear_btn = tk.Button(
            left_buttons_frame,
            text="清空审核",
            command=self.clear_all_results,
            font=("Arial", 9, "bold"),
            bg="#FF5722",
            fg="white",
            width=22
        )
        self.clear_btn.pack(fill=tk.X, padx=2, pady=1)
        
        # 保存Canvas引用以便后续更新
        self.buttons_canvas = buttons_canvas
        
        # 右侧：媒体显示区域（增大区域）
        media_frame = tk.Frame(content_frame, bg="black", relief=tk.SUNKEN, bd=2)
        media_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # 媒体显示标签（使用更大的字体和更少的留白）
        self.media_label = tk.Label(
            media_frame,
            text="请上传TXT文件开始审核",
            font=("Arial", 14),
            bg="black",
            fg="white",
            justify=tk.CENTER,
            wraplength=1000,  # 允许文本换行
            cursor="hand2"  # 鼠标悬停时显示手型光标
        )
        self.media_label.pack(expand=True, fill=tk.BOTH, padx=2, pady=2)
        # 绑定点击事件：播放/暂停
        self.media_label.bind("<Button-1>", lambda e: self.toggle_video_playback())
        # 绑定鼠标移动事件：显示/隐藏控制栏
        self.media_label.bind("<Motion>", self.on_media_mouse_move)
        self.media_label.bind("<Leave>", self.on_media_mouse_leave)
        self.media_label.bind("<Enter>", self.on_media_mouse_enter)
        
        # 视频控制栏（悬浮在视频上方，使用place布局）
        self.video_controls_frame = tk.Frame(media_frame, bg="#1a1a1a", relief=tk.RAISED, bd=1)
        # 初始隐藏，使用place布局悬浮在底部
        self.video_controls_frame.place_forget()
        # 绑定鼠标事件，确保鼠标在控制栏上时不会隐藏
        self.video_controls_frame.bind("<Motion>", self.on_controls_mouse_move)
        self.video_controls_frame.bind("<Enter>", self.on_controls_mouse_enter)
        self.video_controls_frame.bind("<Leave>", self.on_controls_mouse_leave)
        
        # 播放/暂停按钮
        self.play_pause_btn = tk.Button(
            self.video_controls_frame,
            text="⏸",
            command=self.toggle_video_playback,
            font=("Arial", 14),
            bg="#4CAF50",
            fg="white",
            width=3,
            relief=tk.FLAT
        )
        self.play_pause_btn.pack(side=tk.LEFT, padx=5, pady=5)
        
        # 进度条
        progress_frame = tk.Frame(self.video_controls_frame, bg="#1a1a1a")
        progress_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5, pady=5)
        
        self.progress_var = tk.DoubleVar()
        self.progress_scale = tk.Scale(
            progress_frame,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self.progress_var,
            command=self.on_progress_changed,
            bg="#1a1a1a",
            fg="#ffffff",
            troughcolor="#444444",
            highlightthickness=0,
            length=400,
            sliderrelief=tk.FLAT,
            sliderlength=10,
            showvalue=False  # 隐藏百分比显示
        )
        # 绑定拖拽事件
        self.progress_scale.bind("<ButtonPress-1>", lambda e: setattr(self, 'progress_dragging', True))
        self.progress_scale.bind("<ButtonRelease-1>", lambda e: setattr(self, 'progress_dragging', False))
        self.progress_scale.pack(fill=tk.X, expand=True)
        
        # 时间显示
        self.time_label = tk.Label(
            progress_frame,
            text="00:00 / 00:00",
            font=("Arial", 9),
            bg="#1a1a1a",
            fg="#ffffff"
        )
        self.time_label.pack(anchor=tk.W)
        
        # 音量控制
        volume_frame = tk.Frame(self.video_controls_frame, bg="#1a1a1a")
        volume_frame.pack(side=tk.RIGHT, padx=5, pady=5)
        
        tk.Label(
            volume_frame,
            text="🔊",
            font=("Arial", 12),
            bg="#1a1a1a",
            fg="#ffffff"
        ).pack(side=tk.LEFT, padx=2)
        
        self.volume_var = tk.IntVar(value=50)
        self.volume_scale = tk.Scale(
            volume_frame,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self.volume_var,
            command=self.on_volume_changed,
            bg="#1a1a1a",
            fg="#ffffff",
            troughcolor="#444444",
            highlightthickness=0,
            length=100,
            sliderrelief=tk.FLAT,
            sliderlength=10
        )
        self.volume_scale.pack(side=tk.LEFT, padx=2)
        
        # URL显示区域（放在顶部，减少留白）
        url_frame = tk.Frame(self.root, bg="#f0f0f0", relief=tk.SUNKEN, bd=1)
        url_frame.pack(fill=tk.X, padx=10, pady=2)
        
        tk.Label(
            url_frame,
            text="当前URL:",
            font=("Arial", 10, "bold")
        ).pack(side=tk.LEFT, padx=5)
        
        self.url_label = tk.Label(
            url_frame,
            text="",
            font=("Arial", 9),
            fg="blue",
            wraplength=1000,
            justify=tk.LEFT
        )
        self.url_label.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        # 快捷键提示（放在底部，减少留白）
        hint_frame = tk.Frame(self.root, bg="#e0e0e0", relief=tk.SUNKEN, bd=1)
        hint_frame.pack(fill=tk.X, padx=10, pady=2)
        
        hint_text = "快捷键提示: ←键=不可用 | →键=可用 | 回车=剪辑可用 | 空格=播放/暂停 | ↑=上一个 | ↓=下一个"
        tk.Label(
            hint_frame,
            text=hint_text,
            font=("Arial", 8),
            bg="#e0e0e0",
            fg="#666"
        ).pack(pady=2)
        
    def bind_keyboard_events(self):
        """绑定键盘事件"""
        self.root.bind("<Left>", lambda e: self.mark_status("不可用"))
        self.root.bind("<Right>", lambda e: self.mark_status("可用"))
        self.root.bind("<Return>", lambda e: self.mark_status("剪辑可用"))  # 回车键
        self.root.bind("<space>", lambda e: self.toggle_video_playback())  # 空格键：播放/暂停
        self.root.bind("<Down>", lambda e: self.next_item())
        self.root.bind("<Up>", lambda e: self.prev_item())
        
        # 确保焦点在窗口上
        self.root.focus_set()
        
    def get_results_file_path(self, file_path: str) -> str:
        """
        根据输入文件路径生成审核结果文件路径
        
        Returns:
            审核结果文件路径
        """
        # 使用文件路径的hash作为结果文件名，避免路径问题
        file_hash = hashlib.md5(file_path.encode()).hexdigest()[:16]
        file_dir = os.path.dirname(file_path) or os.getcwd()
        results_file = os.path.join(file_dir, f"review_results_{file_hash}.json")
        return results_file
    
    def load_saved_results(self, results_file: str) -> Dict[str, Dict[str, str]]:
        """
        加载已保存的审核结果
        
        Returns:
            字典，key为URL，value为审核结果
        """
        if not os.path.exists(results_file):
            return {}
        
        try:
            with open(results_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                # 转换为字典格式，key为URL
                results_dict = {}
                if isinstance(data, list):
                    for item in data:
                        if 'url' in item:
                            results_dict[item['url']] = item
                elif isinstance(data, dict):
                    results_dict = data
                return results_dict
        except Exception as e:
            print(f"加载审核结果失败: {e}")
            return {}
    
    def save_results_to_file(self):
        """保存审核结果到文件"""
        if not self.results_file_path:
            return
        
        try:
            # 确保所有URL都有结果
            results_dict = {}
            for result in self.results:
                results_dict[result['url']] = {
                    'url': result.get('url', ''),
                    'status': result.get('status', '未审核'),
                    'note': result.get('note', '')
                }
            
            # 保存为JSON格式
            with open(self.results_file_path, 'w', encoding='utf-8') as f:
                json.dump(results_dict, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存审核结果失败: {e}")
    
    def upload_file(self):
        """上传TXT文件"""
        file_path = filedialog.askopenfilename(
            title="选择TXT文件",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")]
        )
        
        if not file_path:
            return
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                self.urls = [line.strip() for line in f if line.strip()]
            
            if not self.urls:
                messagebox.showwarning("警告", "文件为空或没有有效的URL")
                return
            
            # 设置当前文件路径和结果文件路径
            self.current_file_path = file_path
            self.results_file_path = self.get_results_file_path(file_path)
            
            # 加载之前保存的审核结果
            saved_results = self.load_saved_results(self.results_file_path)
            
            # 初始化结果列表，合并已保存的结果
            self.results = []
            loaded_count = 0
            for url in self.urls:
                if url in saved_results:
                    self.results.append(saved_results[url].copy())
                    loaded_count += 1
                else:
                    # 如果没有保存的结果，不添加（保持为空，等待用户审核）
                    pass
            
            self.current_index = 0
            self.file_label.config(text=f"已加载: {os.path.basename(file_path)} ({len(self.urls)}条)")
            
            if loaded_count > 0:
                messagebox.showinfo("提示", f"成功加载 {len(self.urls)} 条URL\n已恢复 {loaded_count} 条审核记录")
            else:
                messagebox.showinfo("成功", f"成功加载 {len(self.urls)} 条URL")
            
            self.update_url_list()  # 更新URL列表
            self.update_display()
            
        except Exception as e:
            messagebox.showerror("错误", f"读取文件失败: {str(e)}")
    
    def update_display(self):
        """更新显示内容"""
        if not self.urls or self.current_index < 0 or self.current_index >= len(self.urls):
            return
        
        # 停止之前的视频播放
        self.stop_video()
        
        current_url = self.urls[self.current_index]
        self.url_label.config(text=current_url)
        
        # 更新进度
        progress_text = f"进度: {self.current_index + 1}/{len(self.urls)}"
        self.progress_label.config(text=progress_text)
        
        # 更新按钮状态
        self.prev_btn.config(state=tk.NORMAL if self.current_index > 0 else tk.DISABLED)
        self.next_btn.config(state=tk.NORMAL if self.current_index < len(self.urls) - 1 else tk.DISABLED)
        
        # 加载备注（如果之前有保存）
        existing_result = next(
            (r for r in self.results if r['url'] == current_url),
            None
        )
        if existing_result and 'note' in existing_result:
            self.note_entry.delete(0, tk.END)
            self.note_entry.insert(0, existing_result.get('note', ''))
        else:
            self.note_entry.delete(0, tk.END)
        
        # 加载并显示媒体
        self.load_media(current_url)
    
    def load_media(self, url: str):
        """加载媒体内容（图片或视频）"""
        # 停止之前的视频并隐藏控制栏
        self.stop_video()
        self.media_label.config(text="加载中...", image="")
        
        # 在新线程中加载，避免阻塞UI
        threading.Thread(target=self._load_media_thread, args=(url,), daemon=True).start()
    
    def _load_media_thread(self, url: str):
        """在后台线程中加载媒体"""
        try:
            # 判断是图片还是视频
            image_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp']
            video_extensions = ['.mp4', '.avi', '.mov', '.mkv', '.webm', '.flv']
            
            url_lower = url.lower()
            is_image = any(url_lower.endswith(ext) for ext in image_extensions)
            is_video = any(url_lower.endswith(ext) for ext in video_extensions)
            
            # 如果无法从扩展名判断，尝试下载并检测
            if not is_image and not is_video:
                try:
                    response = requests.head(url, timeout=5, verify=False, allow_redirects=True)
                    content_type = response.headers.get('Content-Type', '').lower()
                    if 'image' in content_type:
                        is_image = True
                    elif 'video' in content_type:
                        is_video = True
                except:
                    pass
            
            if is_image:
                self.current_media_type = "image"
                self._load_image(url)
            elif is_video:
                self.current_media_type = "video"
                self._load_video_preview(url)
            else:
                # 尝试作为图片加载
                self.current_media_type = "image"
                self._load_image(url)
                
        except Exception as e:
            error_msg = str(e)
            self.root.after(0, lambda msg=error_msg, u=url: self.media_label.config(
                text=f"媒体加载失败: {msg}\n\nURL: {u}",
                image="",
                font=("Arial", 11),
                fg="red"
            ))
    
    def _load_image(self, url: str):
        """加载图片（优化：使用流式加载）"""
        try:
            # 优化：使用stream=True，边下载边处理
            response = requests.get(url, timeout=15, verify=False, stream=True)
            response.raise_for_status()
            
            # 读取内容到内存
            content = b''
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    content += chunk
            
            img = Image.open(io.BytesIO(content))
            
            # 调整图片大小以适应显示区域（增大显示区域）
            # 获取媒体显示区域的实际大小
            media_frame = self.media_label.master
            media_frame.update_idletasks()
            try:
                frame_width = media_frame.winfo_width()
                frame_height = media_frame.winfo_height()
                # 使用实际大小，但设置合理的最小值
                display_width = max(1200, frame_width - 10) if frame_width > 1 else 1200
                display_height = max(700, frame_height - 10) if frame_height > 1 else 700
            except:
                # 如果获取失败，使用较大的默认值
                display_width = 1200
                display_height = 700
            
            img.thumbnail((display_width, display_height), Image.Resampling.LANCZOS)
            
            photo = ImageTk.PhotoImage(img)
            
            # 在主线程中更新UI
            self.root.after(0, lambda: self._update_image(photo))
            
        except Exception as e:
            error_msg = str(e)
            self.root.after(0, lambda msg=error_msg, u=url: self.media_label.config(
                text=f"图片加载失败: {msg}\n\nURL: {u}",
                image="",
                font=("Arial", 11),
                fg="red"
            ))
    
    def _update_image(self, photo):
        """更新图片显示"""
        self.media_label.config(image=photo, text="")
        self.media_label.image = photo  # 保持引用
    
    def _load_video_preview(self, url: str):
        """加载视频预览并在GUI中播放"""
        # 停止之前的视频
        self.stop_video()
        
        # 在新线程中下载并播放视频
        threading.Thread(target=self._download_and_play_video, args=(url,), daemon=True).start()
    
    def _download_and_play_video(self, url: str):
        """下载视频并在GUI中播放（优化：使用流式播放，不完整下载）"""
        try:
            self.root.after(0, lambda: self.media_label.config(
                text="正在加载视频...",
                image=""
            ))
            
            # 优化：直接使用URL打开视频，不下载完整文件
            # 使用OpenCV直接从URL读取（如果支持）
            try:
                # 尝试直接从URL打开（某些格式可能不支持）
                self.video_cap = cv2.VideoCapture(url)
                if self.video_cap.isOpened():
                    # 测试读取第一帧
                    ret, _ = self.video_cap.read()
                    if ret:
                        # 重置到开头
                        self.video_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        # 获取视频信息
                        fps = self.video_cap.get(cv2.CAP_PROP_FPS) or 25
                        self.video_fps = fps
                        frame_count = int(self.video_cap.get(cv2.CAP_PROP_FRAME_COUNT))
                        self.video_total_frames = frame_count
                        self.video_duration = frame_count / fps if fps > 0 else 0
                        self.video_current_frame = 0
                        frame_delay = int(1000 / fps)  # 毫秒
                        # 初始化视频控制栏（但不显示，等鼠标移动时再显示）
                        self.root.after(0, lambda: self._start_video_playback(frame_delay))
                        return
                    else:
                        self.video_cap.release()
            except:
                pass
            
            # 如果直接打开失败，则下载到临时文件（使用更大的chunk size加速）
            self.root.after(0, lambda: self.media_label.config(
                text="正在下载视频...",
                image=""
            ))
            
            # 创建临时文件
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
            temp_file_path = temp_file.name
            temp_file.close()
            
            # 使用更大的chunk size加速下载
            response = requests.get(url, timeout=60, verify=False, stream=True)
            response.raise_for_status()
            
            # 下载文件（使用更大的chunk size）
            with open(temp_file_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=1024*1024):  # 1MB chunks
                    if chunk:
                        f.write(chunk)
            
            self.temp_video_file = temp_file_path
            
            # 使用OpenCV打开视频
            self.video_cap = cv2.VideoCapture(self.temp_video_file)
            
            if not self.video_cap.isOpened():
                raise Exception("无法打开视频文件")
            
            # 获取视频信息
            fps = self.video_cap.get(cv2.CAP_PROP_FPS) or 25
            self.video_fps = fps
            frame_count = int(self.video_cap.get(cv2.CAP_PROP_FRAME_COUNT))
            self.video_total_frames = frame_count
            self.video_duration = frame_count / fps if fps > 0 else 0
            self.video_current_frame = 0
            frame_delay = int(1000 / fps)  # 毫秒
            
            # 初始化视频控制栏（但不显示，等鼠标移动时再显示）
            self.root.after(0, lambda: self._start_video_playback(frame_delay))
            
        except Exception as e:
            error_msg = str(e)
            self.root.after(0, lambda msg=error_msg: self.media_label.config(
                text=f"视频加载失败: {msg}\n\nURL: {url}",
                image="",
                font=("Arial", 11),
                fg="red"
            ))
            if hasattr(self, 'temp_video_file') and self.temp_video_file and os.path.exists(self.temp_video_file):
                try:
                    os.unlink(self.temp_video_file)
                except:
                    pass
            if hasattr(self, 'video_cap') and self.video_cap is not None:
                try:
                    self.video_cap.release()
                    self.video_cap = None
                except:
                    pass
    
    def _show_video_controls(self):
        """显示视频控制栏（使用place布局悬浮在底部）"""
        if self.video_cap is None or self.current_media_type != "video":
            return
        
        # 获取media_frame的尺寸
        media_frame = self.media_label.master
        media_frame.update_idletasks()
        try:
            frame_width = media_frame.winfo_width()
            frame_height = media_frame.winfo_height()
        except:
            frame_width = 1200
            frame_height = 700
        
        # 控制栏宽度和高度
        controls_width = max(800, frame_width - 20)
        controls_height = 60
        
        # 使用place布局，悬浮在底部
        x_pos = (frame_width - controls_width) // 2
        y_pos = frame_height - controls_height - 10
        
        self.video_controls_frame.place(x=x_pos, y=y_pos, width=controls_width, height=controls_height)
        self.play_pause_btn.config(text="⏸")
        self.controls_visible = True
    
    def _hide_video_controls(self):
        """隐藏视频控制栏"""
        self.video_controls_frame.place_forget()
        self.controls_visible = False
    
    def _schedule_hide_controls(self):
        """安排1秒后隐藏控制栏"""
        # 取消之前的定时器
        if self.controls_hide_timer:
            self.root.after_cancel(self.controls_hide_timer)
        
        # 设置新的定时器，1秒后隐藏
        self.controls_hide_timer = self.root.after(1000, self._hide_video_controls)
    
    def on_media_mouse_move(self, event):
        """鼠标在媒体区域移动时显示控制栏"""
        if self.video_cap is None or self.current_media_type != "video":
            return
        
        # 显示控制栏
        if not self.controls_visible:
            self._show_video_controls()
        
        # 重置隐藏定时器
        self._schedule_hide_controls()
    
    def on_media_mouse_enter(self, event):
        """鼠标进入媒体区域"""
        if self.video_cap is None or self.current_media_type != "video":
            return
        
        # 显示控制栏
        if not self.controls_visible:
            self._show_video_controls()
        
        # 重置隐藏定时器
        self._schedule_hide_controls()
    
    def on_media_mouse_leave(self, event):
        """鼠标离开媒体区域时立即隐藏控制栏"""
        # 检查鼠标是否移动到控制栏上
        if self.controls_visible:
            # 获取鼠标位置
            x, y = event.x_root, event.y_root
            try:
                # 检查鼠标是否在控制栏上
                controls_x = self.video_controls_frame.winfo_rootx()
                controls_y = self.video_controls_frame.winfo_rooty()
                controls_width = self.video_controls_frame.winfo_width()
                controls_height = self.video_controls_frame.winfo_height()
                
                if (controls_x <= x <= controls_x + controls_width and 
                    controls_y <= y <= controls_y + controls_height):
                    # 鼠标在控制栏上，不隐藏
                    return
            except:
                pass
            
            # 取消定时器，立即隐藏
            if self.controls_hide_timer:
                self.root.after_cancel(self.controls_hide_timer)
            self._hide_video_controls()
    
    def on_controls_mouse_move(self, event):
        """鼠标在控制栏上移动时重置隐藏定时器"""
        self._schedule_hide_controls()
    
    def on_controls_mouse_enter(self, event):
        """鼠标进入控制栏时取消隐藏定时器"""
        if self.controls_hide_timer:
            self.root.after_cancel(self.controls_hide_timer)
    
    def on_controls_mouse_leave(self, event):
        """鼠标离开控制栏时安排隐藏"""
        self._schedule_hide_controls()
    
    def _start_video_playback(self, frame_delay: int):
        """开始播放视频"""
        self.video_playing = True
        self.play_pause_btn.config(text="⏸")
        # 初始化控制栏（但不显示，等鼠标移动时再显示）
        self.controls_visible = False
        self._play_video_frame(frame_delay)
    
    def _play_video_frame(self, frame_delay: int):
        """播放视频帧"""
        if not self.video_playing or self.video_cap is None:
            return
        
        try:
            ret, frame = self.video_cap.read()
            
            if not ret:
                # 视频播放完毕，停止播放
                self.video_playing = False
                self.play_pause_btn.config(text="▶")
                # 重置到开头
                if self.video_cap is not None:
                    self.video_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    self.video_current_frame = 0
                    self.progress_var.set(0)
                    self.time_label.config(text=f"00:00 / {self._format_time(self.video_duration)}")
                return
            
            # 更新当前帧位置
            self.video_current_frame = int(self.video_cap.get(cv2.CAP_PROP_POS_FRAMES))
            
            # 更新进度条和时间显示（仅在非拖拽状态）
            if self.video_total_frames > 0 and not self.progress_dragging:
                progress = (self.video_current_frame / self.video_total_frames) * 100
                self.progress_var.set(progress)
                
                current_time = self.video_current_frame / self.video_fps if self.video_fps > 0 else 0
                total_time = self.video_duration
                time_str = f"{self._format_time(current_time)} / {self._format_time(total_time)}"
                self.time_label.config(text=time_str)
            
            # 调整帧大小以适应显示区域（增大显示区域）
            # 获取媒体显示区域的实际大小
            media_frame = self.media_label.master
            media_frame.update_idletasks()
            try:
                frame_width = media_frame.winfo_width()
                frame_height = media_frame.winfo_height()
                # 使用实际大小，但设置合理的最小值
                display_width = max(1200, frame_width - 10) if frame_width > 1 else 1200
                display_height = max(700, frame_height - 10) if frame_height > 1 else 700
            except:
                # 如果获取失败，使用较大的默认值
                display_width = 1200
                display_height = 700
            
            height, width = frame.shape[:2]
            aspect_ratio = width / height
            
            if aspect_ratio > display_width / display_height:
                new_width = display_width
                new_height = int(display_width / aspect_ratio)
            else:
                new_height = display_height
                new_width = int(display_height * aspect_ratio)
            
            frame_resized = cv2.resize(frame, (new_width, new_height), interpolation=cv2.INTER_LINEAR)
            
            # 转换为RGB（OpenCV使用BGR）
            frame_rgb = cv2.cvtColor(frame_resized, cv2.COLOR_BGR2RGB)
            
            # 转换为PIL Image
            img = Image.fromarray(frame_rgb)
            photo = ImageTk.PhotoImage(image=img)
            
            # 更新显示
            self.media_label.config(image=photo, text="")
            self.media_label.image = photo  # 保持引用
            
            # 继续播放下一帧
            if self.video_playing:
                self.root.after(frame_delay, lambda: self._play_video_frame(frame_delay))
        except Exception as e:
            # 处理帧显示错误
            self.video_playing = False
            error_msg = str(e)
            self.root.after(0, lambda msg=error_msg: self.media_label.config(
                text=f"视频播放出错: {msg}",
                image="",
                font=("Arial", 11),
                fg="red"
            ))
    
    def stop_video(self):
        """停止视频播放"""
        self.video_playing = False
        self._hide_video_controls()
        
        if self.video_cap is not None:
            self.video_cap.release()
            self.video_cap = None
        
        if self.temp_video_file and os.path.exists(self.temp_video_file):
            try:
                os.unlink(self.temp_video_file)
            except:
                pass
            self.temp_video_file = None
    
    def toggle_video_playback(self):
        """切换视频播放/暂停"""
        if self.video_cap is None or self.current_media_type != "video":
            return
        
        if self.video_playing:
            # 暂停
            self.video_playing = False
            self.play_pause_btn.config(text="▶")
        else:
            # 播放
            if self.video_cap is not None:
                fps = self.video_fps or 25
                frame_delay = int(1000 / fps)
                self.video_playing = True
                self.play_pause_btn.config(text="⏸")
                self._play_video_frame(frame_delay)
    
    def on_progress_changed(self, value):
        """进度条变化时跳转到指定位置"""
        if self.video_cap is None or self.video_total_frames == 0:
            return
        
        try:
            progress = float(value)
            target_frame = int((progress / 100.0) * self.video_total_frames)
            self.video_cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
            self.video_current_frame = target_frame
            
            # 更新时间显示
            current_time = target_frame / self.video_fps if self.video_fps > 0 else 0
            total_time = self.video_duration
            time_str = f"{self._format_time(current_time)} / {self._format_time(total_time)}"
            self.time_label.config(text=time_str)
        except:
            pass
    
    def on_volume_changed(self, value):
        """音量变化（仅UI，实际音量控制需要其他库）"""
        self.volume = int(float(value))
        # 这里可以添加实际的音量控制逻辑，例如使用pygame或vlc
    
    def _format_time(self, seconds: float) -> str:
        """格式化时间显示（MM:SS）"""
        if seconds < 0:
            seconds = 0
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes:02d}:{secs:02d}"
    
    def mark_status(self, status: str):
        """标记当前URL的状态"""
        if not self.urls or self.current_index < 0:
            return
        
        current_url = self.urls[self.current_index]
        
        # 获取备注内容
        note = self.note_entry.get().strip()
        
        # 检查是否已经审核过
        existing_result = next(
            (r for r in self.results if r['url'] == current_url),
            None
        )
        
        if existing_result:
            existing_result['status'] = status
            existing_result['note'] = note
        else:
            self.results.append({
                'url': current_url,
                'status': status,
                'note': note
            })
        
        # 立即保存到文件
        self.save_results_to_file()
        
        # 更新URL列表显示（更新颜色）
        self.update_url_list()
        
        # 清空备注框
        self.note_entry.delete(0, tk.END)
        
        # 自动跳转到下一个
        if self.current_index < len(self.urls) - 1:
            self.current_index += 1
            self.update_display()
        else:
            # 已经是最后一个，显示提示
            messagebox.showinfo("完成", "所有项目已审核完成！")
    
    def _save_current_note(self):
        """保存当前URL的备注"""
        if self.current_index >= 0 and self.current_index < len(self.urls):
            current_url = self.urls[self.current_index]
            current_note = self.note_entry.get().strip()
            existing_result = next(
                (r for r in self.results if r['url'] == current_url),
                None
            )
            if existing_result:
                existing_result['note'] = current_note
                # 如果已有审核结果，保存备注时也立即保存到文件
                self.save_results_to_file()
            elif current_note:  # 如果有备注但还没有审核结果，也保存
                self.results.append({
                    'url': current_url,
                    'status': '未审核',
                    'note': current_note
                })
                # 保存备注时也立即保存到文件
                self.save_results_to_file()
    
    def update_url_list(self):
        """更新URL列表显示"""
        if not self.urls:
            return
        
        # 清空列表
        self.url_listbox.delete(0, tk.END)
        
        # 添加所有URL到列表
        for index, url in enumerate(self.urls):
            # 获取该URL的审核状态
            status = self.get_url_status(url)
            
            # 根据状态设置颜色标签
            if status == "可用":
                color = "#4CAF50"  # 绿色
            elif status == "不可用":
                color = "#f44336"  # 红色
            elif status == "剪辑可用":
                color = "#FF9800"  # 橙色
            else:
                color = "#E0E0E0"  # 浅灰色（未审核）
            
            # 添加URL到列表（显示简短版本）
            short_url = url if len(url) <= 50 else url[:47] + "..."
            self.url_listbox.insert(tk.END, f"{index + 1}. {short_url}")
            
            # 设置标签颜色
            self.url_listbox.itemconfig(index, {'bg': color, 'fg': 'black' if status == "未审核" else 'white'})
        
        # 高亮当前选中的项
        if self.current_index >= 0 and self.current_index < len(self.urls):
            self.url_listbox.selection_set(self.current_index)
            self.url_listbox.see(self.current_index)
    
    def get_url_status(self, url: str) -> str:
        """获取URL的审核状态"""
        result = next((r for r in self.results if r['url'] == url), None)
        if result:
            return result.get('status', '未审核')
        return '未审核'
    
    def on_listbox_select(self, event):
        """处理列表选择事件"""
        selection = self.url_listbox.curselection()
        if selection:
            new_index = selection[0]
            if new_index != self.current_index:
                # 保存当前备注
                self._save_current_note()
                # 切换到选中的URL
                self.current_index = new_index
                self.update_display()
    
    def next_item(self):
        """下一个项目"""
        if self.current_index < len(self.urls) - 1:
            self._save_current_note()  # 保存当前备注
            self.current_index += 1
            self.update_display()
            # 更新列表选中状态
            if self.url_listbox.size() > 0:
                self.url_listbox.selection_clear(0, tk.END)
                self.url_listbox.selection_set(self.current_index)
                self.url_listbox.see(self.current_index)
    
    def prev_item(self):
        """上一个项目"""
        if self.current_index > 0:
            self._save_current_note()  # 保存当前备注
            self.current_index -= 1
            self.update_display()
            # 更新列表选中状态
            if self.url_listbox.size() > 0:
                self.url_listbox.selection_clear(0, tk.END)
                self.url_listbox.selection_set(self.current_index)
                self.url_listbox.see(self.current_index)
    
    def clear_all_results(self):
        """清空所有审核结果"""
        if not self.urls:
            messagebox.showwarning("警告", "没有可清空的数据")
            return
        
        # 确认对话框
        response = messagebox.askyesno(
            "确认清空",
            "确定要清空所有审核结果吗？\n\n此操作将删除所有已审核的状态和备注，无法恢复！"
        )
        
        if not response:
            return
        
        # 清空内存中的结果
        self.results = []
        
        # 清空文件中的结果
        if self.results_file_path and os.path.exists(self.results_file_path):
            try:
                os.remove(self.results_file_path)
            except Exception as e:
                print(f"删除审核结果文件失败: {e}")
        
        # 更新显示
        self.update_url_list()
        if self.current_index >= 0:
            self.update_display()
        
        messagebox.showinfo("成功", "已清空所有审核结果，可以重新开始审核")
    
    def submit_results(self):
        """提交审核结果"""
        if not self.urls:
            messagebox.showwarning("警告", "请先上传文件")
            return
        
        # 保存当前备注（如果正在查看某个URL）
        if self.current_index >= 0 and self.current_index < len(self.urls):
            current_url = self.urls[self.current_index]
            current_note = self.note_entry.get().strip()
            existing_result = next(
                (r for r in self.results if r['url'] == current_url),
                None
            )
            if existing_result:
                existing_result['note'] = current_note
                self.save_results_to_file()
        
        # 检查是否有未审核的记录
        unreviewed_urls = []
        for url in self.urls:
            result = next((r for r in self.results if r['url'] == url), None)
            if not result or result.get('status') == '未审核' or not result.get('status'):
                unreviewed_urls.append(url)
        
        # 如果有未审核的记录，弹出提醒
        if unreviewed_urls:
            unreviewed_count = len(unreviewed_urls)
            message = (
                f"检测到 {unreviewed_count} 条记录尚未审核完成。\n\n"
                f"是否仍要提交？\n\n"
                f"点击'是'：提交当前结果（未审核的记录将标记为'未审核'）\n"
                f"点击'否'：跳转到第一条未审核的记录"
            )
            response = messagebox.askyesno("未审核提醒", message)
            
            if not response:  # 用户选择"否"
                # 跳转到第一条未审核的记录
                first_unreviewed_url = unreviewed_urls[0]
                first_unreviewed_index = self.urls.index(first_unreviewed_url)
                self.current_index = first_unreviewed_index
                self.update_display()
                self.update_url_list()  # 更新列表选中状态
                return
        
        # 确保所有URL都有结果
        for url in self.urls:
            if not any(r['url'] == url for r in self.results):
                self.results.append({
                    'url': url,
                    'status': '未审核',
                    'note': ''
                })
        
        # 保存到文件
        self.save_results_to_file()
        
        messagebox.showinfo("成功", f"已保存 {len(self.results)} 条审核结果")
    
    def export_results(self):
        """导出审核结果"""
        if not self.urls:
            messagebox.showwarning("警告", "请先上传文件")
            return
        
        # 保存当前备注（如果正在查看某个URL）
        if self.current_index >= 0 and self.current_index < len(self.urls):
            current_url = self.urls[self.current_index]
            current_note = self.note_entry.get().strip()
            existing_result = next(
                (r for r in self.results if r['url'] == current_url),
                None
            )
            if existing_result:
                existing_result['note'] = current_note
                self.save_results_to_file()
        
        # 检查是否有未审核的记录
        unreviewed_urls = []
        for url in self.urls:
            result = next((r for r in self.results if r['url'] == url), None)
            if not result or result.get('status') == '未审核' or not result.get('status'):
                unreviewed_urls.append(url)
        
        # 如果有未审核的记录，弹出提醒
        if unreviewed_urls:
            unreviewed_count = len(unreviewed_urls)
            message = (
                f"检测到 {unreviewed_count} 条记录尚未审核完成。\n\n"
                f"是否仍要导出？\n\n"
                f"点击'是'：导出当前结果（未审核的记录将标记为'未审核'）\n"
                f"点击'否'：取消导出"
            )
            response = messagebox.askyesno("未审核提醒", message)
            
            if not response:  # 用户选择"否"
                return
        
        # 确保所有URL都有结果
        all_results = []
        for url in self.urls:
            result = next((r for r in self.results if r['url'] == url), None)
            if result:
                all_results.append(result)
            else:
                all_results.append({
                    'url': url,
                    'status': '未审核',
                    'note': ''
                })
        
        if not all_results:
            messagebox.showwarning("警告", "没有审核结果可导出")
            return
        
        # 选择保存位置
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_filename = f"审核结果_{timestamp}.xlsx"
        
        file_path = filedialog.asksaveasfilename(
            title="保存审核结果",
            defaultextension=".xlsx",
            filetypes=[
                ("Excel文件", "*.xlsx"),
                ("CSV文件", "*.csv"),
                ("所有文件", "*.*")
            ],
            initialfile=default_filename
        )
        
        if not file_path:
            return
        
        try:
            # 创建DataFrame
            df = pd.DataFrame(all_results)
            
            # 保存文件
            if file_path.endswith('.csv'):
                df.to_csv(file_path, index=False, encoding='utf-8-sig')
            else:
                df.to_excel(file_path, index=False)
            
            messagebox.showinfo("成功", f"审核结果已导出到:\n{file_path}")
            
        except Exception as e:
            messagebox.showerror("错误", f"导出失败: {str(e)}")
    
    def cleanup(self):
        """清理资源"""
        self.stop_video()
    
    def __del__(self):
        """析构函数"""
        self.cleanup()


def main():
    """主函数"""
    root = tk.Tk()
    app = URLReviewerGUI(root)
    
    # 绑定窗口关闭事件
    def on_closing():
        app.cleanup()
        root.destroy()
    
    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()


if __name__ == "__main__":
    main()

