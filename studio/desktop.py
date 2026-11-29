"""DXGI Desktop Duplication, sampled locally into one color per LED."""

import ctypes as c
import threading
import sys

from audio import HRESULT, INT, POINTER, call, guid
from geometry import POSITIONS, LEFT, RIGHT, TOP, BOTTOM


IDXGI_DEVICE = guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
IDXGI_OUTPUT1 = guid("00cddea8-939b-4b83-a340-a685226666cc")
TEXTURE2D = guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c")
OUT = c.POINTER(POINTER)
WAIT_TIMEOUT = 0x887A0027
ACCESS_LOST = 0x887A0026
ACCESS_DENIED = 0x80070005


class Texture(c.Structure):
    _fields_ = [(name,INT) for name in ("width","height","mips","array","format","sample_count","sample_quality",
                                      "usage","bind","cpu","misc")]


class Mapped(c.Structure):
    _fields_ = [("memory",POINTER),("pitch",INT),("depth",INT)]


class OutputDesc(c.Structure):
    _fields_ = [("mode",INT*7),("rotation",INT),("system_memory",c.c_int)]


class DXGIError(OSError):
    def __init__(self,result):
        self.code=result & 0xffffffff
        super().__init__(f"DXGI 0x{self.code:08X}")


def require(result):
    if result < 0:
        raise DXGIError(result)


def query(pointer,index,signature,*values):
    require(call(pointer,index,HRESULT,signature,*values))


def release(pointer):
    if pointer:
        call(pointer,2,INT,())


def sample_offsets(width,height,pitch,rotation):
    def clamp(value):
        return max(0.,min(1.,value))
    pixels = []
    for x,y in POSITIONS:
        u,v=clamp((x-LEFT)/(RIGHT-LEFT)),clamp((y-TOP)/(BOTTOM-TOP))
        samples=[]
        for du in (-.024,0,.024):
            for dv in (-.065,-.032,0,.032,.065):
                a,b=clamp(u+du),clamp(v+dv)
                if rotation==2:
                    a,b=b,1-a
                elif rotation==3:
                    a,b=1-a,1-b
                elif rotation==4:
                    a,b=1-b,a
                samples.append(round(a*(width-1))*4 + round(b*(height-1))*pitch)
        pixels.append(samples)
    return pixels


class DesktopCapture:
    def __init__(self,receive):
        self.receive=receive
        self.stop=threading.Event()
        self.thread=None
        self.status=""

    def enable(self,active,monitor=0):
        if self.thread and self.thread.is_alive():
            self.stop.set()
            self.thread.join(1)
            if self.thread.is_alive():
                raise RuntimeError("Захват ожидает освобождения видеодрайвера.")
        self.status=""
        if active:
            if sys.platform!="win32":
                raise ValueError("DXGI доступен в Windows.")
            self.stop.clear()
            self.thread=threading.Thread(target=self.run,args=(monitor,),daemon=True,name="DXGI capture")
            self.thread.start()

    def run(self,monitor):
        while not self.stop.is_set():
            try:
                self.status="Подключение к DXGI…"
                self.capture(monitor)
                return
            except DXGIError as exc:
                self.receive(None)
                self.status=str(exc)
                if exc.code not in (ACCESS_LOST,ACCESS_DENIED) or self.stop.wait(1):
                    return
            except (OSError,ValueError,c.ArgumentError) as exc:
                self.receive(None)
                self.status=str(exc)
                return

    def capture(self,monitor):
        device,context,dxgi,adapter,output,output1,dup,staging=(POINTER() for _ in range(8))
        create=c.WinDLL("d3d11").D3D11CreateDevice
        create.argtypes=(POINTER,INT,POINTER,INT,POINTER,INT,INT,OUT,c.POINTER(INT),OUT)
        create.restype=HRESULT
        try:
            require(create(None,1,None,0x20,None,0,7,c.byref(device),None,c.byref(context)))
            query(device,0,(POINTER,OUT),c.byref(IDXGI_DEVICE),c.byref(dxgi))
            query(dxgi,7,(OUT,),c.byref(adapter))
            query(adapter,7,(INT,OUT),monitor,c.byref(output))
            query(output,0,(POINTER,OUT),c.byref(IDXGI_OUTPUT1),c.byref(output1))
            query(output1,22,(POINTER,OUT),device,c.byref(dup))
            info=c.create_string_buffer(64)
            desc=OutputDesc()
            call(dup,7,None,(POINTER,),c.byref(desc))
            self.status=f"DXGI · экран {monitor+1}"
            offsets=None
            while not self.stop.is_set():
                resource=POINTER()
                texture=POINTER()
                result=call(dup,8,HRESULT,(INT,POINTER,OUT),75,c.byref(info),c.byref(resource))
                if result & 0xffffffff==WAIT_TIMEOUT:
                    continue
                require(result)
                try:
                    query(resource,0,(POINTER,OUT),c.byref(TEXTURE2D),c.byref(texture))
                    if not staging:
                        spec=Texture()
                        call(texture,10,None,(POINTER,),c.byref(spec))
                        if spec.format!=87:
                            raise ValueError("Экран вернул неподдерживаемый формат DXGI.")
                        spec.usage,spec.bind,spec.cpu,spec.misc=3,0,0x20000,0
                        query(device,5,(POINTER,POINTER,OUT),c.byref(spec),None,c.byref(staging))
                    call(context,47,None,(POINTER,POINTER),staging,texture)
                    mapped=Mapped()
                    query(context,14,(POINTER,INT,INT,INT,POINTER),staging,0,1,0,c.byref(mapped))
                    try:
                        if offsets is None:
                            offsets=sample_offsets(spec.width,spec.height,mapped.pitch,desc.rotation)
                        data=c.cast(mapped.memory,c.POINTER(c.c_ubyte))
                        self.receive(tuple(tuple(sum(data[i+ch] for i in indices)//len(indices) for ch in (2,1,0))
                                           for indices in offsets))
                    finally:
                        call(context,15,None,(POINTER,INT),staging,0)
                finally:
                    release(texture)
                    release(resource)
                    query(dup,14,())
                if self.stop.wait(.04):
                    return
        finally:
            for pointer in (staging,dup,output1,output,adapter,dxgi,context,device):
                release(pointer)
