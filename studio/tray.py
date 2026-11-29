"""Windows notification icon and opt-in application-wide controls."""

import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import re
import sys
import threading
import time
import uuid


TRAY_MESSAGE = 0x8001
BINDINGS = {12: (0x27,"next"), 13:(0x25,"previous"), 14:(0x26,"brighter"), 15:(0x28,"dimmer"),
            16:(0x20,"cinema"), 17:(0x21,"sides_up"), 18:(0x22,"sides_down")}


class Tray:
    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.window = None
        self.thread = None
        self.error = None
        self.available = False
        self.editor = None
        self.editor_lock = threading.Lock()

    def hide_editor(self, marker):
        if not self.available:
            raise ValueError("Значок Windows недоступен.")
        if not isinstance(marker,str) or not re.fullmatch(r"Akko Studio [0-9a-f]{32}",marker):
            raise ValueError("Окно Studio не опознано.")
        with self.editor_lock:
            for _ in range(20):
                window = self.find_editor("Chrome_WidgetWin_1",marker)
                if window:
                    pid = w.DWORD()
                    self.window_pid(window,c.byref(pid))
                    if self.show_editor(window,0):
                        self.editor = window,pid.value
                        return
                time.sleep(.025)
        raise ValueError("Открой Studio в отдельном окне из трея.")

    def restore_editor(self):
        with self.editor_lock:
            window = self.editor_handle()
            if not window:
                window = self.find_editor("Chrome_WidgetWin_1","Akko Studio") if self.available else None
            if window and self.show_editor(window,9):
                self.foreground(window)
                return True
            return False

    def editor_handle(self):
        if self.editor:
            handle,pid = self.editor
            current = w.DWORD()
            if self.window_pid(handle,c.byref(current)) and current.value==pid:
                return handle
            self.editor = None
        return None

    def start(self):
        if sys.platform == "win32" and self.thread is None:
            self.thread = threading.Thread(target=self.run,daemon=True,name="Akko tray")
            self.thread.start()

    def close(self):
        if self.window:
            self.post(self.window,0x10,0,0)
        if self.thread:
            self.thread.join(1)
        with self.editor_lock:
            window = self.editor_handle()
            if window:
                self.post(window,0x10,0,0)

    def run(self):
        user,kernel,shell = c.WinDLL("user32"),c.WinDLL("kernel32"),c.WinDLL("shell32")
        procedure = c.WINFUNCTYPE(c.c_ssize_t,w.HWND,w.UINT,w.WPARAM,w.LPARAM)
        result = c.c_ssize_t

        class WindowClass(c.Structure):
            _fields_ = [("style",w.UINT),("proc",procedure),("extras",c.c_int*2),("instance",w.HINSTANCE),
                        ("icon",w.HICON),("cursor",w.HANDLE),("background",w.HANDLE),("menu",w.LPCWSTR),("name",w.LPCWSTR)]

        class IconData(c.Structure):
            _fields_ = [("size",w.DWORD),("window",w.HWND),("id",w.UINT),("flags",w.UINT),("callback",w.UINT),
                        ("icon",w.HICON),("tip",w.WCHAR*128),("state",w.DWORD),("mask",w.DWORD),("info",w.WCHAR*256),
                        ("version",w.UINT),("infoTitle",w.WCHAR*64),("infoFlags",w.DWORD),("guid",c.c_byte*16),("balloon",w.HICON)]

        def bind(dll,name,result_type,*args):
            method = getattr(dll,name)
            method.argtypes,method.restype = args,result_type
            return method

        instance=bind(kernel,"GetModuleHandleW",w.HMODULE,w.LPCWSTR)(None)
        register=bind(user,"RegisterClassW",w.ATOM,c.POINTER(WindowClass))
        unregister=bind(user,"UnregisterClassW",w.BOOL,w.LPCWSTR,w.HINSTANCE)
        create=bind(user,"CreateWindowExW",w.HWND,w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,
                    w.HWND,w.HMENU,w.HINSTANCE,w.LPVOID)
        default=bind(user,"DefWindowProcW",result,w.HWND,w.UINT,w.WPARAM,w.LPARAM)
        notify=bind(shell,"Shell_NotifyIconW",w.BOOL,w.DWORD,c.POINTER(IconData))
        load_icon=bind(user,"LoadIconW",w.HICON,w.HINSTANCE,c.c_void_p)
        load_image=bind(user,"LoadImageW",w.HANDLE,w.HINSTANCE,w.LPCWSTR,w.UINT,c.c_int,c.c_int,w.UINT)
        destroy_icon=bind(user,"DestroyIcon",w.BOOL,w.HICON)
        self.find_editor=bind(user,"FindWindowW",w.HWND,w.LPCWSTR,w.LPCWSTR)
        self.window_pid=bind(user,"GetWindowThreadProcessId",w.DWORD,w.HWND,c.POINTER(w.DWORD))
        self.show_editor=bind(user,"ShowWindowAsync",w.BOOL,w.HWND,c.c_int)
        destroy=bind(user,"DestroyWindow",w.BOOL,w.HWND)
        self.post=bind(user,"PostMessageW",w.BOOL,w.HWND,w.UINT,w.WPARAM,w.LPARAM)
        receive=bind(user,"GetMessageW",w.BOOL,c.POINTER(w.MSG),w.HWND,w.UINT,w.UINT)
        send=bind(user,"DispatchMessageW",result,c.POINTER(w.MSG))
        register_key=bind(user,"RegisterHotKey",w.BOOL,w.HWND,c.c_int,w.UINT,w.UINT)
        unregister_key=bind(user,"UnregisterHotKey",w.BOOL,w.HWND,c.c_int)
        new_menu=bind(user,"CreatePopupMenu",w.HMENU)
        add=bind(user,"AppendMenuW",w.BOOL,w.HMENU,w.UINT,c.c_size_t,w.LPCWSTR)
        remove_menu=bind(user,"DestroyMenu",w.BOOL,w.HMENU)
        cursor=bind(user,"GetCursorPos",w.BOOL,c.POINTER(w.POINT))
        foreground=bind(user,"SetForegroundWindow",w.BOOL,w.HWND)
        self.foreground=foreground
        show=bind(user,"TrackPopupMenu",w.BOOL,w.HMENU,w.UINT,c.c_int,c.c_int,c.c_int,w.HWND,w.LPVOID)
        taskbar=bind(user,"RegisterWindowMessageW",w.UINT,w.LPCWSTR)("TaskbarCreated")
        controls = {1:("Открыть Akko Studio","open"),2:("Следующая сцена","next"),3:("Предыдущая сцена","previous"),
                    4:("Ярче","brighter"),5:("Темнее","dimmer"),6:("Пауза анимации","pause"),
                    7:("Режим кино","cinema"),8:("Выйти","quit")}
        metric=bind(user,"GetSystemMetrics",c.c_int,c.c_int)
        icon_path=Path(__file__).resolve().parent/"web"/"akko-studio.ico"
        custom_icon=load_image(None,str(icon_path),1,metric(49),metric(50),0x10)
        icon_data = IconData(size=c.sizeof(IconData),id=1,flags=7,callback=TRAY_MESSAGE,icon=custom_icon or load_icon(None,32512),
                             tip="Akko Studio")

        @procedure
        def process(window,message,parameter,payload):
            if message == taskbar and taskbar:
                self.available=bool(notify(0,c.byref(icon_data)))
            elif message == TRAY_MESSAGE and payload&0xffff in (0x202,0x205):
                if payload&0xffff == 0x202:
                    self.dispatch("open")
                else:
                    menu=new_menu()
                    if menu:
                        try:
                            for item,(label,_) in controls.items():
                                add(menu,0,item,label)
                            point=w.POINT()
                            cursor(c.byref(point))
                            foreground(window)
                            selected = show(menu,0x102,point.x,point.y,0,window,None)
                            if selected in controls:
                                self.dispatch(controls[selected][1])
                            self.post(window,0,0,0)
                        finally:
                            remove_menu(menu)
                return 0
            elif message == 0x312 and parameter in BINDINGS:
                self.dispatch(BINDINGS[parameter][1])
                return 0
            elif message == 0x10:
                self.available=False
                notify(2,c.byref(icon_data))
                for item in BINDINGS:
                    unregister_key(window,item)
                destroy(window)
                return 0
            elif message == 2:
                user.PostQuitMessage(0)
                return 0
            return default(window,message,parameter,payload)

        name="AkkoTray_"+uuid.uuid4().hex
        if not register(c.byref(WindowClass(proc=process,instance=instance,name=name))):
            self.error = "Windows не зарегистрировала окно трея."
            if custom_icon:
                destroy_icon(custom_icon)
            return
        try:
            self.window=create(0,name,"Akko Studio",0,0,0,0,0,None,None,instance,None)
            if not self.window:
                self.error = "Windows не создала окно трея."
                return
            icon_data.window=self.window
            self.available=bool(notify(0,c.byref(icon_data)))
            if not self.available:
                self.error = "Значок трея недоступен."
            blocked=[]
            for item,(key,action) in BINDINGS.items():
                if not register_key(self.window,item,0x4003,key):
                    blocked.append(action)
            if blocked:
                self.error = "Заняты комбинации: " + ", ".join(blocked)
            event=w.MSG()
            while receive(c.byref(event),None,0,0)>0:
                send(c.byref(event))
        finally:
            self.available=False
            self.window=None
            unregister(name,instance)
            if custom_icon:
                destroy_icon(custom_icon)
